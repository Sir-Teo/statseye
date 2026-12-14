// Single-threaded NBA path sampler. The binary protocol is local to engine.py.
// Stream game by game. No clock, file, network, or game-result inputs.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>
#include <string>

using namespace std;
constexpr int K = 20, N = 25, B = 8, R = 48, S = 5, HEADER = 12;
using Five = array<int, S>;
using Box = array<uint16_t, B>;
enum { MIN, PTS, REB, AST, THREE, FGA, FGM, FTM };

void check(bool ok, const char *error) {
    if (!ok)
        throw runtime_error(error);
}

struct Random {
    uint64_t state;
    uint64_t next() {
        uint64_t z = (state += 0x9e3779b97f4a7c15ULL);
        z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
        z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
        return z ^ (z >> 31);
    }
    double uniform() { return ((next() >> 12) + .5) * 0x1p-52; }
    double normal() { return sqrt(-2 * log(uniform())) * cos(6.283185307179586 * uniform()); }
};

struct Input {
    double total, margin, counts[2], reference[2];
    double x[2][K][8];
    double law[2][K + 1][K + 1];
};
struct Result {
    uint16_t meta[HEADER]{};
    Box box[2][N]{};
};
static_assert(sizeof(Input) == (6 + 2 * K * 8 + 2 * (K + 1) * (K + 1)) * sizeof(double));
static_assert(sizeof(Result) == (HEADER + 2 * N * B) * sizeof(uint16_t));

struct Role {
    double play, start, minutes, quality;
    double weight[6]; // 2, 3, line, miss, rebound and assist
    void set(double p, double s, double m, double pts, double reb, double ast, double threes,
             double shots) {
        play = p;
        start = s;
        minutes = m;
        const double denom = m + 4;
        quality = clamp((pts + 4 * .46) / denom - .46, -.35, .55);
        weight[0] = (max(.0, pts * .84 - 3 * threes) + .9) / denom;
        weight[1] = (threes + .10) / denom;
        weight[2] = (pts + .8 * shots + 1.8) / denom;
        weight[3] = (shots + 1.2) / denom;
        weight[4] = (reb + .5) / denom;
        weight[5] = (ast + .18) / denom;
    }
};

struct Side {
    int n;
    Role role[N];
    double law[N][N]{};
    double gap;
    Side(const Input &a, int team) {
        check(a.counts[team] >= 1 && a.counts[team] <= K, "bad roster");
        n = int(a.counts[team]);
        double volume = 0;
        for (int i = 0; i < n; i++) {
            const auto &x = a.x[team][i];
            role[i].set(x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7]);
            volume += x[0] * x[2];
        }
        gap = clamp(240. - volume, 1., 200.);
        for (int i = n; i < n + S; i++)
            role[i].set(clamp(gap / 60., .02, 1.), .025, max(12., gap / 5), 4., 2., 1., .4, 3.6);
        // Each reserve is a separate identity. Split the outside mass.
        for (int i = 0; i < n + S; i++)
            for (int j = 0; j < n + S; j++) {
                law[i][j] =
                    a.law[team][min(n, i)][min(n, j)] / ((i >= n ? S : 1) * (j >= n ? S : 1));
            }
    }
};

struct Rotation {
    Five court[R]{}, extra{};
    int active[N], count = 0, minutes[N]{}, changes = 0, first = 0;
    double value = 0;
    Rotation(const Side &s, Random &rng) {
        double target[N]{}, start[N]{};
        // Draw even when unavailable so overrides reuse other players' noise.
        for (int i = 0; i < s.n + S; i++) {
            const Role &r = s.role[i];
            bool in = rng.uniform() < r.play;
            target[i] = clamp(r.minutes + 5. * rng.normal(), 1., 48.);
            start[i] = log((r.start + .001) / (1.001 - r.start)) - log(-log(rng.uniform()));
            if (in)
                active[count++] = i;
        }
        for (int i = s.n; count < S; i++) {
            if (find(active, active + count, i) == active + count)
                active[count++] = i;
        }
        // Project the conditional minutes to a feasible regulation total.
        for (int iter = 0; iter <= count; iter++) {
            double sum = 0;
            for (int a = 0; a < count; a++)
                sum += target[active[a]];
            double error = 240 - sum;
            if (abs(error) < 1e-8)
                break;
            int free = 0;
            for (int a = 0; a < count; a++)
                free += error > 0 ? target[active[a]] < 48 : target[active[a]] > 1;
            check(free > 0, "no feasible minute budget");
            for (int a = 0; a < count; a++) {
                double &v = target[active[a]];
                if (error > 0 ? v < 48 : v > 1)
                    v = clamp(v + error / free, 1., 48.);
            }
        }
        // Random-offset systematic rounding gives exactly 240 integer minutes.
        int left[N]{}, assigned = 0;
        double offset = rng.uniform(), cumulative = 0;
        for (int a = 0; a < count; a++) {
            int i = active[a];
            cumulative += target[i];
            int next = a + 1 == count ? 240 : int(cumulative + offset);
            left[i] = next - assigned;
            assigned = next;
            check(left[i] >= 1 && left[i] <= 48, "rounding failure");
            value += left[i] * s.role[i].quality;
        }
        const int opening = 4 + int(rng.uniform() * 4);
        bool on[N]{};
        for (int t = 0; t < R; t++) {
            int remain = R - t;
            int out = -1, in = -1;
            if (t == opening && !first) {
                // Sample the opening pair conditional on this simulated five.
                double sum = 0;
                for (int i : court[t - 1])
                    if (left[i] < remain)
                        for (int a = 0; a < count; a++) {
                            int j = active[a];
                            if (!on[j] && left[j])
                                sum += s.law[i][j];
                        }
                double u = sum * rng.uniform();
                for (int i : court[t - 1])
                    if (left[i] < remain && out < 0)
                        for (int a = 0; a < count; a++) {
                            int j = active[a];
                            if (!on[j] && left[j] && (u -= s.law[i][j]) < 0) {
                                out = i;
                                in = j;
                                break;
                            }
                        }
            }
            double priority[S] = {-1e9, -1e9, -1e9, -1e9, -1e9};
            auto &lineup = court[t];
            for (int a = 0; a < count; a++) {
                int i = active[a];
                if (!left[i])
                    continue;
                double score = t == 0 ? start[i]
                                      : (t + 1.) * target[i] / R - minutes[i] +
                                            (on[i] ? (t < opening ? 80. : 6.) : 0.);
                if (i == out)
                    score -= 100;
                if (i == in)
                    score += 100;
                if (left[i] == remain)
                    score += 1000; // must play every remaining minute
                if (score <= priority[S - 1])
                    continue;
                int j = S - 1;
                while (j > 0 && score > priority[j - 1]) {
                    priority[j] = priority[j - 1];
                    lineup[j] = lineup[j - 1];
                    --j;
                }
                priority[j] = score;
                lineup[j] = i;
            }
            check(priority[S - 1] > -1e9, "incomplete lineup");
            int incoming = 0;
            for (int i : lineup) {
                incoming += !on[i];
                left[i]--;
                minutes[i]++;
            }
            if (t && incoming) {
                changes += incoming;
                if (!first)
                    first = t;
            }
            fill(on, on + N, false);
            for (int i : lineup)
                on[i] = true;
        }
        for (int a = 0; a < count; a++)
            check(!left[active[a]], "unused minutes");
        extra = court[R - 1];
    }
};

int choose(const Side &s, const Five &lineup, Random &rng, int stat, int exclude = -1) {
    double w[S], sum = 0;
    int last = -1;
    for (int a = 0; a < S; a++) {
        int i = lineup[a];
        w[a] = i == exclude ? 0 : s.role[i].weight[stat];
        sum += w[a];
        if (w[a] > 0)
            last = i;
    }
    double u = rng.uniform() * sum;
    for (int a = 0; a < S; a++)
        if ((u -= w[a]) < 0)
            return lineup[a];
    return last;
}

// A possession ends with a turnover, a defensive board or a score.
// Offensive boards extend the same possession. Only on-court players qualify.
int possession(const Side &attack, const Side &defense, const Five &own, const Five &opp,
               Box *offense, Box *defending, double two, Random &rng) {
    for (int chance = 0; chance < 4; chance++) {
        double u = rng.uniform();
        if (u < .135) {
            int i = choose(attack, own, rng, 1);
            offense[i][THREE]++;
            offense[i][PTS] += 3;
            offense[i][FGA]++;
            offense[i][FGM]++;
            if (rng.uniform() < .81)
                offense[choose(attack, own, rng, 5, i)][AST]++;
            return 3;
        }
        if (u < .169) {
            int i = choose(attack, own, rng, 2);
            offense[i][FTM]++;
            offense[i][PTS]++;
            return 1;
        }
        if (u < .169 + two) {
            if (rng.uniform() < .205) {
                int i = choose(attack, own, rng, 2);
                offense[i][FTM] += 2;
                offense[i][PTS] += 2;
            } else {
                int i = choose(attack, own, rng, 0);
                offense[i][FGA]++;
                offense[i][FGM]++;
                offense[i][PTS] += 2;
                if (rng.uniform() < .55)
                    offense[choose(attack, own, rng, 5, i)][AST]++;
            }
            return 2;
        }
        if (u >= .864)
            return 0;
        offense[choose(attack, own, rng, 3)][FGA]++;
        if (chance < 3 && rng.uniform() < .235) {
            offense[choose(attack, own, rng, 4)][REB]++;
        } else {
            defending[choose(defense, opp, rng, 4)][REB]++;
            return 0;
        }
    }
    throw runtime_error("unresolved possession");
}

// Invert E[points] with a bounded offensive-rebound continuation.
double two_rate(double goal) {
    double lo = .05, hi = .64;
    for (int k = 0; k < 20; k++) {
        double mid = (lo + hi) / 2;
        double more = (.864 - .169 - mid) * .235;
        double mean = (.439 + 2 * mid) * (1 + more * (1 + more * (1 + more)));
        if (mean < goal)
            lo = mid;
        else
            hi = mid;
    }
    return (lo + hi) * .5;
}

Result simulate(const Input &a, const Side sides[2], uint64_t seed, double strength, bool trace) {
    Random r0{seed}, r1{seed ^ 0xb824aa1ba87f2925ULL}, rng{seed ^ 0x9128d0ac8e03c923ULL};
    Rotation rot[2] = {Rotation(sides[0], r0), Rotation(sides[1], r1)};
    Result result{};
    int points[2]{};
    double pace = clamp(100 + .14 * (a.total - 227), 90., 110.);
    int count = clamp(int(pace + 4.1 * rng.normal() + .5), 75, 130);
    double two[2];
    result.meta[1] = count;
    for (int j = 0; j < 2; j++) {
        const auto &roll = rot[j];
        double mean = (a.total + (j ? -a.margin : a.margin)) / 2;
        mean += strength * (roll.value - a.reference[j]);
        two[j] = two_rate(mean / pace);
        result.meta[6 + j] = roll.changes;
        result.meta[8 + j] = roll.first;
        result.meta[10 + j] = roll.count;
    }
    for (int period = 0;; period++) {
        check(period <= 16, "overtime limit");
        int duration = period ? 5 : R;
        int possessions = period ? max(6, int(pace * 5 / R + 1.5 * rng.normal() + .5)) : count;
        int k = 0;
        for (int minute = 0; minute < duration; minute++) {
            const Five &home = period ? rot[0].extra : rot[0].court[minute];
            const Five &away = period ? rot[1].extra : rot[1].court[minute];
            for (int i : home)
                result.box[0][i][MIN]++;
            for (int i : away)
                result.box[1][i][MIN]++;
            while (k * duration < (minute + 1) * possessions) {
                points[0] += possession(sides[0], sides[1], home, away, result.box[0],
                                        result.box[1], two[0], rng);
                points[1] += possession(sides[1], sides[0], away, home, result.box[1],
                                        result.box[0], two[1], rng);
                k++;
            }
            if (trace) {
                fprintf(stderr, "%d %d %d %d %d", period, minute, k, points[0], points[1]);
                for (int i : home)
                    fprintf(stderr, " %d", i);
                for (int i : away)
                    fprintf(stderr, " %d", i);
                fprintf(stderr, "\n");
            }
        }
        check(k == possessions, "clock drift");
        if (!period) {
            result.meta[2] = points[0];
            result.meta[3] = points[1];
        }
        if (points[0] != points[1]) {
            result.meta[0] = period;
            result.meta[4] = points[0];
            result.meta[5] = points[1];
            break;
        }
    }
    return result;
}

int main(int argc, char **argv) {
    try {
        check(argc == 4, "expected draws, strength and trace flag");
        int draws = stoi(argv[1]);
        double strength = stod(argv[2]);
        bool trace = stoi(argv[3]) != 0;
        check(draws >= 1 && draws <= 65536 && strength >= 0 && strength <= 1, "invalid parameters");
        uint64_t seed;
        while (fread(&seed, sizeof(seed), 1, stdin) == 1) {
            Input game;
            check(fread(&game, sizeof(game), 1, stdin) == 1, "short game");
            Side sides[2] = {Side(game, 0), Side(game, 1)};
            Random keys{seed};
            for (int i = 0; i < draws; i++) {
                Result out = simulate(game, sides, keys.next(), strength, trace);
                check(fwrite(&out, sizeof(out), 1, stdout) == 1, "short write");
            }
        }
        return ferror(stdin) || fflush(stdout) != 0;
    } catch (const exception &e) {
        fprintf(stderr, "%s\n", e.what());
        return 1;
    }
}
