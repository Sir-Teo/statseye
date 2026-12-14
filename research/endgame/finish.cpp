// W305. Reuse frozen W290 rotation and possession rules in one translation
// unit. Rename its standalone entry point so the original replay stays pinned.
#define main original_sampler_main
#include "../paths/path.cpp"
#undef main
#include <vector>

struct Action {
    uint8_t minute, side, points, made, misses;
};
static_assert(sizeof(Action) == 5);
struct Segment {
    int8_t lead;
    uint8_t n;
    Action row[64];
};
static_assert(sizeof(Segment) == 322);

struct History {
    struct Choice {
        int id, flip;
    };
    vector<Segment> segments;
    vector<Choice> by_lead[25];

    explicit History(int size) : segments(size) {
        check(fread(segments.data(), sizeof(Segment), size, stdin) == size_t(size),
              "short history");
        for (int i = 0; i < size; i++) {
            auto &s = segments[i];
            check(s.n > 0 && s.n <= 64, "bad length");
            for (int j = 0; j < s.n; j++) {
                auto &a = s.row[j];
                check(a.minute <= 1 && a.side <= 1 && a.points <= 10 && a.misses < 32 &&
                          (a.made == 0 || a.made == 2 || a.made == 3) && a.made <= a.points,
                      "invalid action");
            }
            for (int f : {0, 1})
                by_lead[12 + clamp((f ? -1 : 1) * int(s.lead), -12, 12)].push_back({i, f});
        }
    }
    Choice sample(int lead, Random &rng) const {
        const auto &local = by_lead[12 + clamp(lead, -12, 12)];
        // Reflection doubles each record, hence 40 units for a 20-game prior.
        if (rng.uniform() * (local.size() + 40) < local.size())
            return local[size_t(rng.uniform() * local.size())];
        return {int(rng.uniform() * segments.size()), int(rng.uniform() < .5)};
    }
};

void credit(const Action &a, const Side &s, const Side &other, const Five &own, const Five &opp,
            Box *off, Box *def, Random &r) {
    for (int j = 0; j < a.misses; j++) {
        off[choose(s, own, r, 3)][FGA]++;
        if (j + 1 < a.misses || a.points || r.uniform() < .235)
            off[choose(s, own, r, 4)][REB]++;
        else
            def[choose(other, opp, r, 4)][REB]++;
    }
    if (!a.points)
        return;
    int scorer = choose(s, own, r, a.made ? int(a.made == 3) : 2);
    auto &box = off[scorer];
    box[PTS] += a.points;
    box[FTM] += a.points - a.made;
    if (a.made) {
        box[FGA]++;
        box[FGM]++;
        box[THREE] += a.made == 3;
        if (r.uniform() < (a.made == 3 ? .81 : .55))
            off[choose(s, own, r, 5, scorer)][AST]++;
    }
}

Result draw(const Input &a, const Side sides[2], uint64_t seed, const History &history,
            bool replace, bool trace) {
    Random r0{seed}, r1{seed ^ 0xb824aa1ba87f2925ULL}, rng{seed ^ 0x9128d0ac8e03c923ULL};
    Rotation rot[2] = {Rotation(sides[0], r0), Rotation(sides[1], r1)};
    Result out{};
    int points[2]{};
    double pace = clamp(100 + .14 * (a.total - 227), 90., 110.);
    int count = clamp(int(pace + 4.1 * rng.normal() + .5), 75, 130);
    double two[2];
    for (int j : {0, 1}) {
        double mean =
            (a.total + (j ? -a.margin : a.margin)) / 2 + .35 * (rot[j].value - a.reference[j]);
        two[j] = two_rate(mean / pace);
        out.meta[6 + j] = rot[j].changes;
        out.meta[8 + j] = rot[j].first;
        out.meta[10 + j] = rot[j].count;
    }
    History::Choice pick{};
    int tail_count[2]{};
    for (int period = 0;; period++) {
        check(period <= 16, "overtime limit");
        int duration = period ? 5 : R;
        int possessions = period ? max(6, int(pace * 5 / R + 1.5 * rng.normal() + .5)) : count;
        int k = 0;
        for (int t = 0; t < duration; t++) {
            const Five *lineup[2];
            for (int j : {0, 1}) {
                lineup[j] = period ? &rot[j].extra : &rot[j].court[t];
                for (int i : *lineup[j])
                    out.box[j][i][MIN]++;
            }
            if (!period && replace && t >= 46) {
                if (t == 46)
                    pick = history.sample(points[0] - points[1], rng);
                const auto &s = history.segments[pick.id];
                for (int i = 0; i < s.n; i++) {
                    auto &x = s.row[i];
                    if (x.minute != t - 46)
                        continue;
                    int j = x.side ^ pick.flip;
                    credit(x, sides[j], sides[1 - j], *lineup[j], *lineup[1 - j], out.box[j],
                           out.box[1 - j], rng);
                    points[j] += x.points;
                    tail_count[j]++;
                }
            } else {
                while (k * duration < (t + 1) * possessions) {
                    for (int j : {0, 1})
                        points[j] += possession(sides[j], sides[1 - j], *lineup[j], *lineup[1 - j],
                                                out.box[j], out.box[1 - j], two[j], rng);
                    k++;
                }
            }
            if (trace) {
                fprintf(stderr, "%d %d %d %d %d", period, t,
                        k + (period ? 0 : min(tail_count[0], tail_count[1])), points[0], points[1]);
                for (auto p : lineup)
                    for (int i : *p)
                        fprintf(stderr, " %d", i);
                fprintf(stderr, "\n");
            }
        }
        if (!period) {
            out.meta[1] = k + min(tail_count[0], tail_count[1]);
            out.meta[2] = points[0];
            out.meta[3] = points[1];
        }
        if (points[0] != points[1]) {
            out.meta[0] = period;
            out.meta[4] = points[0];
            out.meta[5] = points[1];
            return out;
        }
    }
}

int main(int argc, char **argv) {
    try {
        check(argc == 5, "expected history size, draws, replacement and trace flags");
        int n = stoi(argv[1]), draws = stoi(argv[2]);
        bool replace = stoi(argv[3]), trace = stoi(argv[4]);
        check(n > 0 && n <= 100000 && draws > 0 && draws <= 65536 && (!trace || draws == 1),
              "invalid size");
        History h(n);
        uint64_t key;
        while (fread(&key, sizeof(key), 1, stdin) == 1) {
            Input a;
            check(fread(&a, sizeof(a), 1, stdin) == 1, "short game");
            Side sides[2] = {Side(a, 0), Side(a, 1)};
            Random keys{key};
            for (int i = 0; i < draws; i++) {
                auto v = draw(a, sides, keys.next(), h, replace, trace);
                check(fwrite(&v, sizeof(v), 1, stdout) == 1, "short write");
            }
        }
        return ferror(stdin) || fflush(stdout) != 0;
    } catch (const exception &e) {
        fprintf(stderr, "%s\n", e.what());
        return 1;
    }
}
