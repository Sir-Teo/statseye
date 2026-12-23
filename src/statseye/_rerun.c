/* The loops of statseye._rerun: Rerun.loss and Parts.told, step for step, and the same numbers to within rounding.
   Built by hand with ``python -m statseye._fast``. Nothing needs it: it only saves time. */

#include <math.h>
#include <stdlib.h>
#include <string.h>

enum { TURN, ASK, LEARN };
enum { WHAT, I, J, HOME, LATE, HI, AJ, MINE, GAME, WIDTH };
enum { S_HOME, S_HOME_SD, S_HOME_DRIFT, S_SD, S_DRIFT, S_CARRY, S_NEW, S_MEET, S_OUT, S_BAND, S_ENDS, S_COUNT = S_ENDS + 4 };

static double phi(double x) { return 0.5 * (1 + erf(x * 0.70710678118654752440)); }
static double inside(double x) { return x < -1 ? -1 : x > 1 ? 1 : x; }

/* The chances of a loss, a draw and a win, as Skill._three. */
static void three(const double *s, double gap, double var, double band, double wide, double *p) {
    double level = s[S_BAND] * exp(band), out = s[S_OUT] * exp(wide), close = sqrt(out * out + var);
    double home = phi((gap - level) / close), away = 1 - phi((gap + level) / close);
    p[0] = fmax(1e-9, away), p[1] = fmax(1e-9, 1 - home - away), p[2] = fmax(1e-9, home);
    double total = p[0] + p[1] + p[2];
    for (int i = 0; i < 3; i++) p[i] /= total;
}

/* The chances of a loss and a win where nothing ends level. */
static void two(const double *s, double gap, double var, double wide, double *p) {
    double out = s[S_OUT] * exp(wide), up = phi(gap / sqrt(out * out + var)), down = fmax(1e-9, 1 - up);
    up = fmax(1e-9, up), p[0] = down / (up + down), p[1] = up / (up + down);
}

/* As Skill._learn_ends. */
static void learn_ends(const double *s, double gap, double var, double margin, double *x, double *u) {
    const double step = 1e-3;
    if (!(s[S_BAND] > 0)) { /* One number to learn, and no draw. */
        double now[2], up[2], told = 0;
        two(s, gap, var, x[1], now), two(s, gap, var, x[1] + step, up);
        for (int i = 0; i < 2; i++) up[i] = (log(up[i]) - log(now[i])) / step, told += now[i] * up[i] * up[i];
        double c = 1 / (1 / u[2] + told);
        x[1] = inside(x[1] + c * up[margin > 0]), u[2] = c + s[S_ENDS + 3] * s[S_ENDS + 3];
        return;
    }
    double now[3], up[2][3], told[3] = {0, 0, 0}, a = u[0], b = u[1], c = u[2];
    three(s, gap, var, x[0], x[1], now);
    three(s, gap, var, x[0] + step, x[1], up[0]);
    three(s, gap, var, x[0], x[1] + step, up[1]);
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 2; j++) up[j][i] = (log(up[j][i]) - log(now[i])) / step;
        told[0] += now[i] * up[0][i] * up[0][i];
        told[1] += now[i] * up[0][i] * up[1][i];
        told[2] += now[i] * up[1][i] * up[1][i];
    }
    double det = a * c - b * b, a1 = c / det + told[0], b1 = -b / det + told[1], c1 = a / det + told[2];
    det = a1 * c1 - b1 * b1, a = c1 / det, b = -b1 / det, c = a1 / det;
    int came = margin > 0 ? 2 : margin < 0 ? 0 : 1;
    x[0] = inside(x[0] + a * up[0][came] + b * up[1][came]);
    x[1] = inside(x[1] + b * up[0][came] + c * up[1][came]);
    u[0] = a + s[S_ENDS + 2] * s[S_ENDS + 2], u[1] = b, u[2] = c + s[S_ENDS + 3] * s[S_ENDS + 3];
}

/* Apply the m updates held back, a row of them each. What is not asked for again is left as it is:
   ``last`` tells at which step each side is met for the last time. One half is worked out, a tile at
   a time so that it stays near, and the other is the same. */
static void flush(double *restrict cov, const double *restrict held, const int *last, int now, int size, int n, int m) {
    enum { TILE = 64 };
    if (m == 1) { /* With few sides it is quicker to do all of it at once. */
        for (int i = 0; i < n; i++) {
            double *restrict row = cov + (size_t)i * size, p = held[i];
            if (last[i] > now)
                for (int j = 0; j < n; j++) row[j] -= p * held[j];
        }
        return;
    }
    for (int from = 0; from < n; from += TILE) {
        int to = from + TILE < n ? from + TILE : n;
        for (int i = from; i < n; i++) {
            if (last[i] <= now) continue;
            double *restrict row = cov + (size_t)i * size;
            int k = 0, end = i + 1 < to ? i + 1 : to;
            for (; k + 4 <= m; k += 4) {
                const double *restrict h = held + (size_t)k * size;
                const double *restrict g = h + size, *restrict f = g + size, *restrict e = f + size;
                double p = h[i], q = g[i], r = f[i], t = e[i];
                for (int j = from; j < end; j++) row[j] -= p * h[j] + q * g[j] + r * f[j] + t * e[j];
            }
            for (; k < m; k++) {
                const double *restrict h = held + (size_t)k * size;
                double p = h[i];
                for (int j = from; j < end; j++) row[j] -= p * h[j];
            }
        }
        for (int i = from; i < n; i++)
            for (int j = from; j < to && j < i; j++) cov[(size_t)j * size + i] = cov[(size_t)i * size + j];
    }
}

/* The summed loss. Below nothing if there is no room, and not a number if no filter can have these
   settings. ``gaps`` may be null, and so may ``price``: for each game the chances of a loss, a level end
   and a win that stand in for what came, the first of them below nothing where there are none. */
double statseye_loss(int count, const int *steps, const double *days, const double *margins, const double *shown,
                     const double *noise, int size, const double *s, int skip, double *gaps, const double *price) {
    const int most = size < 64 ? 1 : 48;
    double *cov = calloc((size_t)size * size, sizeof *cov), *held = calloc((size_t)most * size, sizeof *held);
    double *mean = calloc(size, sizeof *mean), *col = calloc(size, sizeof *col), way[48];
    int *last = calloc(size, sizeof *last);
    double wide = s[S_SD] * s[S_SD], drift = s[S_DRIFT] * s[S_DRIFT], home_drift = s[S_HOME_DRIFT] * s[S_HOME_DRIFT];
    double carry = s[S_CARRY], grown = 0, grown_home = 0, total = 0;
    double ends[2] = {0, 0}, unsure[3] = {s[S_ENDS] * s[S_ENDS], 0, s[S_ENDS + 1] * s[S_ENDS + 1]};
    int n = 1, m = 0, asked = 0, learns = s[S_ENDS + 1] > 0;
    if (!cov || !held || !mean || !col || !last) {
        total = -1;
        goto done;
    }
#define COV(a, b) cov[(size_t)(a) * size + (b)]
#define HELD(k, a) held[(size_t)(k) * size + (a)]
    last[0] = count;
    for (int t = 0; t < count; t++) {
        const int *x = steps + (size_t)t * WIDTH;
        if (x[WHAT] == TURN) continue;
        int i = x[WHAT] == LEARN ? x[HI] : x[I], j = x[WHAT] == LEARN ? x[AJ] : x[J];
        if (i > 0) last[i] = t;
        if (j > 0) last[j] = t;
    }
    mean[0] = s[S_HOME], cov[0] = s[S_HOME_SD] * s[S_HOME_SD];
    for (int t = 0; t < count; t++) {
        const int *x = steps + (size_t)t * WIDTH;
        grown += drift * days[t], grown_home += home_drift * days[t];
        if (x[WHAT] == TURN) {
            flush(cov, held, last, t, size, n, m), m = 0;
            for (int a = 1; a < n; a++) {
                for (int b = 1; b < n; b++) COV(a, b) *= carry * carry;
                COV(a, 0) *= carry, COV(0, a) *= carry, mean[a] *= carry;
                COV(a, a) += carry * carry * grown + (1 - carry * carry) * wide;
            }
            cov[0] += grown_home, grown = grown_home = 0;
            continue;
        }
        int i = x[I], j = x[J], home = x[HOME];
        double margin = margins[t], start = 0, gap = 0, var = 0;
        if (x[WHAT] == ASK && (++asked <= skip || !x[MINE])) continue;
        if (i < 0 || j < 0) /* Two that are both new say nothing of each other. */
            start = (x[LATE] ? s[S_NEW] : 0) + s[S_MEET] * (j >= 0 ? mean[j] : i >= 0 ? mean[i] : 0);
        if (x[WHAT] == LEARN) {
            if (i < 0) i = x[HI], mean[i] = start, COV(i, i) = wide - grown, n++;
            if (j < 0) j = x[AJ], mean[j] = start, COV(j, j) = wide - grown, n++;
        }
        for (int k = 0; k < m; k++) way[k] = (i < 0 ? 0 : HELD(k, i)) - (j < 0 ? 0 : HELD(k, j)) + (home ? HELD(k, 0) : 0);
        gap = (i < 0 ? start : mean[i]) - (j < 0 ? start : mean[j]) + (home ? mean[0] : 0);
        var = (i < 0 ? wide : COV(i, i) + grown) + (j < 0 ? wide : COV(j, j) + grown);
        if (i >= 0 && j >= 0) var -= 2 * COV(i, j);
        if (home) var += cov[0] + grown_home + 2 * ((i < 0 ? 0 : COV(i, 0)) - (j < 0 ? 0 : COV(j, 0)));
        for (int k = 0; k < m; k++) var -= way[k] * way[k];
        double sure = fmax(var, 0);
        if (x[WHAT] == ASK) {
            const double *q = price ? price + (size_t)x[GAME] * 3 : NULL;
            if (q && q[0] < 0) q = NULL;
            if (gaps) *gaps++ = gap;
            if (s[S_BAND] > 0) {
                double p[3];
                three(s, gap, sure, ends[0], ends[1], p);
                if (q) {
                    total -= q[0] * log(p[0]) + q[1] * log(p[1]) + q[2] * log(p[2]);
                    continue;
                }
                total -= log(p[margin > 0 ? 2 : margin < 0 ? 0 : 1]);
                continue;
            }
            double p[2];
            two(s, gap, sure, ends[1], p);
            if (q) total -= (q[0] + q[1] / 2) * log(p[0]) + (q[2] + q[1] / 2) * log(p[1]);
            else total -= margin != 0 ? log(p[margin > 0]) : (log(p[0]) + log(p[1])) / 2;
            continue;
        }
        if (learns && x[MINE] && (s[S_BAND] > 0 || margin != 0)) learn_ends(s, gap, sure, margin, ends, unsure);
        const double *restrict p = &COV(i, 0), *restrict q = &COV(j, 0);
        for (int a = 0; a < n; a++) col[a] = p[a] - q[a];
        if (home) {
            for (int a = 0; a < n; a++) col[a] += cov[a];
            col[0] += grown_home;
        }
        col[i] += grown, col[j] -= grown;
        for (int k = 0; k < m; k++) {
            const double *restrict h = &HELD(k, 0);
            for (int a = 0; a < n; a++) col[a] -= way[k] * h[a];
        }
        double seen = var + noise[x[GAME]], move = (shown[x[GAME]] - gap) / seen, root = 1 / sqrt(seen);
        if (!(seen > 0)) {
            total = NAN;
            goto done;
        }
        double *restrict h = &HELD(m, 0);
        memset(h, 0, sizeof *h * size);
        for (int a = 0; a < n; a++) mean[a] += col[a] * move, h[a] = col[a] * root;
        if (++m == most) flush(cov, held, last, t, size, n, m), m = 0;
    }
done:
    free(cov), free(held), free(mean), free(col), free(last);
    return total;
}

enum { K_SD, K_DRIFT, K_CARRY, K_MEAN, K_NEW, K_MEET, K_FADE, K_WIDTH };

/* The same for sides of any parts, and for facts of a game. A step's parts are from[t] to from[t + 1]:
   which part (below nothing if nobody has met it yet), its kind, its weight, and the place in the step
   of the part it meets, or below nothing. Parts are numbered as they are first learned of, and the first
   is the home edge. What fades is held as ``left`` times what is written, so that a day changes one number
   of its kind and not all of them. The loss of each question is put into ``told``. Not 0 if no room, or no such filter. */
int statseye_parts(int count, const int *what, const double *days, const int *late, const int *from, const int *id,
                   const int *kind, const double *weight, const int *face, const double *margins, const double *shown,
                   const double *noise, const int *mine, int size, int kinds, const double *table, const double *s, double *told,
                   const double *price) {
    const int most = size < 64 ? 1 : 48;
    double *cov = calloc((size_t)size * size, sizeof *cov), *held = calloc((size_t)most * size, sizeof *held);
    double *mean = calloc(size, sizeof *mean), *col = calloc(size, sizeof *col), *grown = calloc(kinds, sizeof *grown), way[48];
    double *left = malloc(sizeof *left * kinds);
    double *keep = calloc(size, sizeof *keep), *start = calloc(count ? from[count] + 1 : 1, sizeof *start);
    int *last = calloc(size, sizeof *last), *of = calloc(size, sizeof *of);
    double ends[2] = {0, 0}, unsure[3] = {s[S_ENDS] * s[S_ENDS], 0, s[S_ENDS + 1] * s[S_ENDS + 1]};
    int n = 1, m = 0, learns = s[S_ENDS + 1] > 0, bad = 0;
    if (!cov || !held || !mean || !col || !grown || !keep || !start || !last || !of || !left) {
        bad = 1;
        goto done;
    }
    for (int k = 0; k < kinds; k++) left[k] = 1;
    last[0] = count;
    for (int t = 0; t < count; t++)
        for (int e = from[t]; e < from[t + 1]; e++)
            if (id[e] > 0) last[id[e]] = t;
    mean[0] = table[K_MEAN], cov[0] = table[K_SD] * table[K_SD];
    for (int t = 0; t < count; t++) {
        int small = 0;
        for (int k = 0; k < kinds; k++) {
            const double *x = table + k * K_WIDTH;
            double more = x[K_DRIFT] * x[K_DRIFT] * days[t];
            if (x[K_FADE] > 0) {
                double f = pow(0.5, days[t] / x[K_FADE]);
                f = fmax(f, 1e-100);
                more += (1 - f * f) * x[K_SD] * x[K_SD], left[k] *= f, small |= left[k] < 1e-4;
            }
            grown[k] += more / (left[k] * left[k]);
        }
        if (what[t] == TURN || small) { /* A new season, or what is written has grown too large to be exact. */
            flush(cov, held, last, t, size, n, m), m = 0;
            for (int a = 0; a < n; a++) keep[a] = left[of[a]] * (what[t] == TURN ? table[of[a] * K_WIDTH + K_CARRY] : 1);
            for (int a = 0; a < n; a++) {
                double c = keep[a], sd = table[of[a] * K_WIDTH + K_SD], carry = what[t] == TURN ? table[of[a] * K_WIDTH + K_CARRY] : 1;
                for (int b = 0; b < n; b++) COV(a, b) *= c * keep[b];
                COV(a, a) += c * c * grown[of[a]] + (1 - carry * carry) * sd * sd, mean[a] *= c;
            }
            memset(grown, 0, sizeof *grown * kinds);
            for (int k = 0; k < kinds; k++) left[k] = 1;
            if (what[t] == TURN) continue;
        }
        const int a0 = from[t], a1 = from[t + 1], known = n;
        double gap = 0, var = 0;
#define KNOWN(e) (id[e] >= 0 && id[e] < known)
        for (int e = a0; e < a1; e++) { /* All before any is set, as two that are both new say nothing of each other. */
            const double *k = table + kind[e] * K_WIDTH;
            if (KNOWN(e)) continue;
            start[e] = k[K_MEAN] + (late[t] ? k[K_NEW] : 0) + (face[e] >= 0 && KNOWN(a0 + face[e]) ? k[K_MEET] * left[kind[a0 + face[e]]] * mean[id[a0 + face[e]]] : 0);
        }
        for (int e = a0; e < a1; e++) {
            if (KNOWN(e)) continue;
            double sd = table[kind[e] * K_WIDTH + K_SD], f = left[kind[e]];
            if (what[t] == ASK)
                gap += weight[e] * start[e], var += weight[e] * weight[e] * sd * sd;
            else
                mean[id[e]] = start[e] / f, of[id[e]] = kind[e], COV(id[e], id[e]) = sd * sd / (f * f) - grown[kind[e]], n++;
        }
#undef KNOWN
        memset(way, 0, sizeof way);
        for (int e = a0; e < a1; e++) {
            int i = id[e];
            if (i < 0) continue;
            double w = weight[e] * left[kind[e]];
            gap += w * mean[i], var += w * w * (COV(i, i) + grown[kind[e]]);
            for (int f = a0; f < e; f++)
                if (id[f] >= 0) var += 2 * w * weight[f] * left[kind[f]] * COV(i, id[f]);
            for (int k = 0; k < m; k++) way[k] += w * HELD(k, i);
        }
        for (int k = 0; k < m; k++) var -= way[k] * way[k];
        double sure = fmax(var, 0), margin = margins[t];
        if (what[t] == ASK) {
            double p[3];
            const double *q = price && price[0] >= 0 ? price : NULL;
            if (price) price += 3;
            if (s[S_BAND] > 0) {
                three(s, gap, sure, ends[0], ends[1], p);
                *told++ = q ? -(q[0] * log(p[0]) + q[1] * log(p[1]) + q[2] * log(p[2])) : -log(p[margin > 0 ? 2 : margin < 0 ? 0 : 1]);
            } else {
                two(s, gap, sure, ends[1], p);
                if (q) *told++ = -((q[0] + q[1] / 2) * log(p[0]) + (q[2] + q[1] / 2) * log(p[1]));
                else *told++ = margin != 0 ? -log(p[margin > 0]) : -(log(p[0]) + log(p[1])) / 2;
            }
            continue;
        }
        if (learns && mine[t] && (s[S_BAND] > 0 || margin != 0)) learn_ends(s, gap, sure, margin, ends, unsure);
        memset(col, 0, sizeof *col * n);
        for (int e = a0; e < a1; e++) {
            const double *restrict p = &COV(id[e], 0), w = weight[e] * left[kind[e]];
            for (int a = 0; a < n; a++) col[a] += w * p[a];
        }
        for (int e = a0; e < a1; e++) col[id[e]] += weight[e] * left[kind[e]] * grown[kind[e]];
        for (int k = 0; k < m; k++) {
            const double *restrict h = &HELD(k, 0);
            for (int a = 0; a < n; a++) col[a] -= way[k] * h[a];
        }
        double seen = var + noise[t], move = (shown[t] - gap) / seen, root = 1 / sqrt(seen);
        if (!(seen > 0)) {
            bad = 2;
            goto done;
        }
        double *restrict h = &HELD(m, 0);
        memset(h, 0, sizeof *h * size);
        for (int a = 0; a < n; a++) mean[a] += col[a] * move, h[a] = col[a] * root;
        if (++m == most) flush(cov, held, last, t, size, n, m), m = 0;
    }
done:
    free(cov), free(held), free(mean), free(col), free(grown), free(keep), free(start), free(last), free(of), free(left);
    return bad;
}
