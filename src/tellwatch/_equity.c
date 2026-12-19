/*
 * Hand evaluation and equity for Texas hold'em, as a small CPython extension.
 *
 * Cards are integers 0..51: rank = card >> 2 (0 = deuce .. 12 = ace),
 * suit = card & 3. A 7-card hand gets a score where a larger number is a
 * better hand; equal scores split the pot.
 *
 * Equity is computed in batches so that Python makes one call per batch,
 * not one per hand: the per-row work is small and call overhead would
 * otherwise dominate.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <string.h>

#define MAX_KNOWN_OPP 9

/* Highest card of a 5-card straight in a 13-bit rank mask, or -1. */
static int straight_top(unsigned mask) {
    for (int top = 12; top >= 4; top--)
        if (((mask >> (top - 4)) & 0x1F) == 0x1F) return top;
    if ((mask & 0x100F) == 0x100F) return 3; /* A-2-3-4-5 */
    return -1;
}

/* Pack up to `n` highest ranks of `mask` into `score`, 4 bits each. */
static uint32_t pack_top(unsigned mask, int n, uint32_t score, int shift) {
    for (int r = 12; r >= 0 && n > 0; r--) {
        if (mask & (1u << r)) {
            score |= (uint32_t)r << shift;
            shift -= 4;
            n--;
        }
    }
    return score;
}

static uint32_t eval7(const int *c) {
    unsigned suit_mask[4] = {0, 0, 0, 0};
    int count[13] = {0};
    unsigned all = 0;
    for (int i = 0; i < 7; i++) {
        int r = c[i] >> 2, s = c[i] & 3;
        suit_mask[s] |= 1u << r;
        count[r]++;
        all |= 1u << r;
    }
    /* With 7 cards a flush rules out quads and full houses, so check it first. */
    for (int s = 0; s < 4; s++) {
        if (__builtin_popcount(suit_mask[s]) >= 5) {
            int sf = straight_top(suit_mask[s]);
            if (sf >= 0) return (8u << 20) | ((uint32_t)sf << 16);
            return pack_top(suit_mask[s], 5, 5u << 20, 16);
        }
    }
    int quad = -1, trips[2], n_trips = 0, pairs[3], n_pairs = 0;
    for (int r = 12; r >= 0; r--) {
        if (count[r] == 4) quad = r;
        else if (count[r] == 3) trips[n_trips++] = r;
        else if (count[r] == 2) pairs[n_pairs++] = r;
    }
    if (quad >= 0)
        return pack_top(all & ~(1u << quad), 1, (7u << 20) | ((uint32_t)quad << 16), 12);
    if (n_trips >= 1 && (n_trips >= 2 || n_pairs >= 1)) {
        int pair = n_pairs ? pairs[0] : -1;
        if (n_trips >= 2 && trips[1] > pair) pair = trips[1];
        return (6u << 20) | ((uint32_t)trips[0] << 16) | ((uint32_t)pair << 12);
    }
    int st = straight_top(all);
    if (st >= 0) return (4u << 20) | ((uint32_t)st << 16);
    if (n_trips == 1)
        return pack_top(all & ~(1u << trips[0]), 2, (3u << 20) | ((uint32_t)trips[0] << 16), 12);
    if (n_pairs >= 2) {
        unsigned rest = all & ~(1u << pairs[0]) & ~(1u << pairs[1]);
        return pack_top(rest, 1,
                        (2u << 20) | ((uint32_t)pairs[0] << 16) | ((uint32_t)pairs[1] << 12), 8);
    }
    if (n_pairs == 1)
        return pack_top(all & ~(1u << pairs[0]), 3, (1u << 20) | ((uint32_t)pairs[0] << 16), 12);
    return pack_top(all, 5, 0, 16);
}

/* xorshift64*: fast, good enough for Monte Carlo, seeded per row. */
static inline uint64_t rng_next(uint64_t *s) {
    uint64_t x = *s;
    x ^= x >> 12; x ^= x << 25; x ^= x >> 27;
    *s = x;
    return x * 0x2545F4914F6CDD1DULL;
}

/*
 * One showdown: hero's share of the pot (1, 0, or 1/k on a k-way tie for best).
 * `board` must hold 5 cards; `opp` holds n_opp hole pairs.
 */
static double showdown(const int *hero, const int *board, const int *opp, int n_opp) {
    int cards[7];
    memcpy(cards + 2, board, 5 * sizeof(int));
    cards[0] = hero[0]; cards[1] = hero[1];
    uint32_t mine = eval7(cards);
    int ties = 0;
    for (int k = 0; k < n_opp; k++) {
        cards[0] = opp[2 * k]; cards[1] = opp[2 * k + 1];
        uint32_t theirs = eval7(cards);
        if (theirs > mine) return 0.0;
        if (theirs == mine) ties++;
    }
    return 1.0 / (1 + ties);
}

/*
 * Equity of one row. Known opponents' cards are fixed; `n_rand` further
 * opponents get random hole cards. Exact enumeration is used when nothing is
 * random and at most two board cards remain, and on the river against one
 * random hand; otherwise `samples` Monte Carlo draws.
 */
static double equity_row(const int *hero, const int *board, int n_board,
                         const int *known, int n_known, int n_rand,
                         int samples, uint64_t seed) {
    int used[52] = {0};
    used[hero[0]] = used[hero[1]] = 1;
    for (int i = 0; i < n_board; i++) used[board[i]] = 1;
    for (int i = 0; i < 2 * n_known; i++) used[known[i]] = 1;
    int deck[52], n_deck = 0;
    for (int c = 0; c < 52; c++) if (!used[c]) deck[n_deck++] = c;

    int full_board[5], opp[2 * (MAX_KNOWN_OPP + 9)];
    memcpy(full_board, board, n_board * sizeof(int));
    memcpy(opp, known, 2 * n_known * sizeof(int));
    int need = 5 - n_board, n_opp = n_known + n_rand;

    if (n_rand == 0 && need <= 2) {
        double total = 0.0;
        long runs = 0;
        if (need == 0) return showdown(hero, full_board, opp, n_opp);
        if (need == 1) {
            for (int i = 0; i < n_deck; i++) {
                full_board[4] = deck[i];
                total += showdown(hero, full_board, opp, n_opp);
                runs++;
            }
        } else {
            for (int i = 0; i < n_deck; i++)
                for (int j = i + 1; j < n_deck; j++) {
                    full_board[3] = deck[i]; full_board[4] = deck[j];
                    total += showdown(hero, full_board, opp, n_opp);
                    runs++;
                }
        }
        return runs ? total / runs : 0.0;
    }

    /* River against one random hand: every possible holding, exactly. */
    if (n_rand == 1 && n_known == 0 && need == 0) {
        double total = 0.0;
        long runs = 0;
        for (int i = 0; i < n_deck; i++)
            for (int j = i + 1; j < n_deck; j++) {
                opp[0] = deck[i]; opp[1] = deck[j];
                total += showdown(hero, full_board, opp, 1);
                runs++;
            }
        return total / runs;
    }

    uint64_t s = seed ? seed : 0x9E3779B97F4A7C15ULL;
    int draw = need + 2 * n_rand;
    if (draw > n_deck) return 0.0;
    double total = 0.0;
    for (int it = 0; it < samples; it++) {
        /* Partial Fisher-Yates: the first `draw` slots become the sample. */
        for (int i = 0; i < draw; i++) {
            int j = i + (int)(rng_next(&s) % (uint64_t)(n_deck - i));
            int t = deck[i]; deck[i] = deck[j]; deck[j] = t;
        }
        for (int i = 0; i < need; i++) full_board[n_board + i] = deck[i];
        for (int i = 0; i < 2 * n_rand; i++) opp[2 * n_known + i] = deck[need + i];
        total += showdown(hero, full_board, opp, n_opp);
    }
    return total / samples;
}

static PyObject *py_eval7(PyObject *self, PyObject *args) {
    Py_buffer buf;
    if (!PyArg_ParseTuple(args, "y*", &buf)) return NULL;
    if (buf.len != 7) {
        PyBuffer_Release(&buf);
        PyErr_SetString(PyExc_ValueError, "eval7 needs exactly 7 cards");
        return NULL;
    }
    int c[7];
    const unsigned char *p = buf.buf;
    for (int i = 0; i < 7; i++) {
        if (p[i] > 51) {
            PyBuffer_Release(&buf);
            PyErr_SetString(PyExc_ValueError, "card out of range 0..51");
            return NULL;
        }
        c[i] = p[i];
    }
    PyBuffer_Release(&buf);
    return PyLong_FromUnsignedLong(eval7(c));
}

/*
 * equity(hero, board, n_board, known, n_known, n_rand, out, samples, seed)
 *
 * hero: int8 [N,2]; board: int8 [N,5]; n_board: int8 [N];
 * known: int8 [N,MAX_KNOWN_OPP,2]; n_known: int8 [N]; n_rand: int8 [N];
 * out: float64 [N], written in place. Row i is seeded with seed + i so that
 * results do not depend on how rows are batched.
 */
static PyObject *py_equity(PyObject *self, PyObject *args) {
    Py_buffer hero, board, nb, known, nk, nr, out;
    int samples;
    unsigned long long seed;
    if (!PyArg_ParseTuple(args, "y*y*y*y*y*y*w*iK", &hero, &board, &nb, &known, &nk,
                          &nr, &out, &samples, &seed))
        return NULL;
    Py_ssize_t n = nb.len;
    PyObject *result = NULL;
    if (hero.len != 2 * n || board.len != 5 * n || known.len != 2 * MAX_KNOWN_OPP * n ||
        nk.len != n || nr.len != n || out.len != (Py_ssize_t)sizeof(double) * n) {
        PyErr_SetString(PyExc_ValueError, "equity: array sizes do not match");
        goto done;
    }
    if (samples < 1) {
        PyErr_SetString(PyExc_ValueError, "equity: samples must be >= 1");
        goto done;
    }
    const int8_t *h = hero.buf, *b = board.buf, *nbp = nb.buf, *k = known.buf,
                 *nkp = nk.buf, *nrp = nr.buf;
    for (Py_ssize_t i = 0; i < n; i++) {
        if (nbp[i] < 0 || nbp[i] > 5 || nkp[i] < 0 || nkp[i] > MAX_KNOWN_OPP || nrp[i] < 0 ||
            nkp[i] + nrp[i] < 1 || nkp[i] + nrp[i] > 9) {
            PyErr_Format(PyExc_ValueError, "equity: bad counts in row %zd", i);
            goto done;
        }
        int seen[52] = {0};
        int total_cards = 2 + nbp[i] + 2 * nkp[i];
        int cards[2 + 5 + 2 * MAX_KNOWN_OPP], m = 0;
        cards[m++] = h[2 * i]; cards[m++] = h[2 * i + 1];
        for (int j = 0; j < nbp[i]; j++) cards[m++] = b[5 * i + j];
        for (int j = 0; j < 2 * nkp[i]; j++) cards[m++] = k[2 * MAX_KNOWN_OPP * i + j];
        for (int j = 0; j < total_cards; j++) {
            if (cards[j] < 0 || cards[j] > 51 || seen[cards[j]]++) {
                PyErr_Format(PyExc_ValueError, "equity: invalid or repeated card in row %zd", i);
                goto done;
            }
        }
    }
    double *o = out.buf;
    Py_BEGIN_ALLOW_THREADS
    for (Py_ssize_t i = 0; i < n; i++) {
        int hc[2] = {h[2 * i], h[2 * i + 1]}, bc[5], kc[2 * MAX_KNOWN_OPP];
        for (int j = 0; j < nbp[i]; j++) bc[j] = b[5 * i + j];
        for (int j = 0; j < 2 * nkp[i]; j++) kc[j] = k[2 * MAX_KNOWN_OPP * i + j];
        o[i] = equity_row(hc, bc, nbp[i], kc, nkp[i], nrp[i], samples, seed + (uint64_t)i * 0x9E3779B97F4A7C15ULL);
    }
    Py_END_ALLOW_THREADS
    result = Py_None;
    Py_INCREF(result);
done:
    PyBuffer_Release(&hero); PyBuffer_Release(&board); PyBuffer_Release(&nb);
    PyBuffer_Release(&known); PyBuffer_Release(&nk); PyBuffer_Release(&nr);
    PyBuffer_Release(&out);
    return result;
}

static PyMethodDef methods[] = {
    {"eval7", py_eval7, METH_VARARGS, "Score of a 7-card hand given as 7 bytes; larger is better."},
    {"equity", py_equity, METH_VARARGS, "Batch hold'em equity; see _equity.c for the layout."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_equity", NULL, -1, methods};

PyMODINIT_FUNC PyInit__equity(void) {
    PyObject *m = PyModule_Create(&module);
    if (m) PyModule_AddIntConstant(m, "MAX_KNOWN_OPP", MAX_KNOWN_OPP);
    return m;
}
