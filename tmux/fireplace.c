/*
 * fireplace: a fire that fills the whole terminal, as wide and tall as the
 * window, following every resize. Any key quits.
 *
 * Built by the `fireplace` launcher next to this file. Plain C99, no
 * libraries: truecolor half-block pixels (two per cell), a fixed-rate heat
 * simulation drawn at the display rate with interpolation between steps,
 * sparks moved in real time, and only the cells that changed are re-sent.
 *
 *   fireplace [--fps N]               N defaults to $FIREPLACE_FPS, else 60
 *             [--seconds S --stats]   stop after S seconds, then print the frame rate got
 *   fireplace --bench N --size WxH    N frames to stdout, timing on stderr
 *   fireplace --ppm FILE --size WxH   one frame as an image, for checking
 */
#include <errno.h>
#include <math.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/time.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#ifndef LEVELS
#define LEVELS 40 /* color steps, cold to white-hot: more costs bytes, not looks */
#endif
#ifndef INTERP
#define INTERP 1
#endif
#ifndef HYST
#define HYST 0.8f
#endif
#ifndef JITTER
#define JITTER 0 /* per-pixel random drift: lively, but every pixel changes every step */
#endif
#ifndef SWAY
#define SWAY 1.6f
#endif
#ifndef EMBER_FLICKER
#define EMBER_FLICKER 0.0f
#endif
#define MAX_SPARKS 512

/* The look. COOL sets the flame height (higher is shorter); the noise
   scales set the size of the tongues. */
#ifndef COOL
#define COOL 1.2f
#endif
#ifndef COOL_FLOOR
#define COOL_FLOOR 0.35f
#endif
#ifndef COOL_NOISE
#define COOL_NOISE 6.0f
#endif
#ifndef NOISE_X
#define NOISE_X 0.2f
#endif
#ifndef NOISE_Y
#define NOISE_Y 0.05f
#endif
#ifndef WIND
#define WIND 0.3f
#endif
#ifndef EMBER
#define EMBER 0.45f
#endif

/* ---------- small helpers ---------- */

static uint32_t rng = 0x9e3779b9u;
static inline uint32_t xr(void) {
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}
static inline float frand(void) { return (xr() >> 8) * (1.0f / 16777216.0f); }

static double now_s(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static inline float clampf(float v, float lo, float hi) { return v < lo ? lo : v > hi ? hi : v; }

/* Value noise: smooth, deterministic, any coordinates. */
static inline float hash2(int x, int y) {
    uint32_t h = (uint32_t)x * 374761393u + (uint32_t)y * 668265263u;
    h = (h ^ (h >> 13)) * 1274126177u;
    return ((h ^ (h >> 16)) & 0xffffff) * (1.0f / 16777215.0f);
}
static inline float noise2(float x, float y) {
    int xi = (int)floorf(x), yi = (int)floorf(y);
    float fx = x - xi, fy = y - yi;
    fx = fx * fx * (3 - 2 * fx);
    fy = fy * fy * (3 - 2 * fy);
    float a = hash2(xi, yi), b = hash2(xi + 1, yi);
    float c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}

/* ---------- the fire ---------- */

static int W, H;                /* pixels: W = columns, H = 2 * rows */
static int cols, rows;
static float *heat, *prev_heat; /* W * H, row 0 at the top */
static float *cool_row;         /* per-column cooling scale */
static float *level;            /* the color level each pixel shows, unrounded */
static uint8_t *px;             /* LEVELS index per pixel, after overlay */
static uint16_t *shown;         /* what each cell shows now: top << 8 | bottom */
static long steps;              /* simulation steps since start */
static double sim_hz;

typedef struct { float x, y, vx, vy, life, max_life; } Spark;
static Spark sparks[MAX_SPARKS];
static int nsparks;
static float spark_budget;

static void fire_free(void) {
    free(heat);
    free(prev_heat);
    free(cool_row);
    free(level);
    free(px);
    free(shown);
    heat = prev_heat = cool_row = level = NULL;
    px = NULL;
    shown = NULL;
}

static void fire_step(void);

static void fire_init(int c, int r) {
    fire_free();
    cols = c < 1 ? 1 : c;
    rows = r < 1 ? 1 : r;
    W = cols;
    H = rows * 2;
    heat = calloc((size_t)W * H, sizeof *heat);
    prev_heat = calloc((size_t)W * H, sizeof *prev_heat);
    cool_row = malloc((size_t)W * sizeof *cool_row);
    level = calloc((size_t)W * H, sizeof *level);
    px = calloc((size_t)W * H, 1);
    shown = malloc((size_t)cols * rows * sizeof *shown);
    if (!heat || !prev_heat || !cool_row || !level || !px || !shown) {
        fputs("fireplace: out of memory\n", stderr);
        exit(1);
    }
    memset(shown, 0xff, (size_t)cols * rows * sizeof *shown);
    /* Flames rise one pixel per step; scale the rate with the height so a
       short and a tall window burn at the same pace. */
    sim_hz = clampf(H * 0.55f, 32, 110);
    /* Slightly shorter flames at the outer edges, like a hearth. */
    for (int x = 0; x < W; x++) {
        float e = fabsf((x + 0.5f) / W * 2 - 1);
        cool_row[x] = 1.0f + 1.6f * powf(e, 6);
    }
    nsparks = 0;
    /* Warm up so the fire is already burning on the first frame. */
    for (int i = 0; i < H + 40; i++) fire_step();
    memcpy(prev_heat, heat, (size_t)W * H * sizeof *heat);
}

static void fire_step(void) {
    float *t = prev_heat;
    prev_heat = heat;
    heat = t;
    const float *old = prev_heat;
    float *h = heat;
    steps++;
    float tt = steps / (float)sim_hz;

    /* The ember bed: the bottom two pixel rows, clumpy and slowly shifting,
       with a fast flicker on top. */
    for (int x = 0; x < W; x++) {
        float n = noise2(x * 0.11f + tt * 0.35f, tt * 0.9f);
        float m = noise2(x * 0.033f - tt * 0.12f, 7.3f + tt * 0.25f);
        float v = EMBER + 0.6f * n * n + 0.3f * m + (frand() - 0.5f) * EMBER_FLICKER;
        h[(H - 1) * W + x] = clampf(v, 0, 1.15f);
        h[(H - 2) * W + x] = clampf(v * 0.97f, 0, 1.1f);
    }

    /* Everything above rises out of the rows below it, drifts with a slow
       wind, and cools by a noise field that rises with it, which carves the
       heat into separate tongues. */
    float base = COOL / H;
    /* Wind: the chance a pixel's heat comes from the left or the right. */
    float wind = (noise2(tt * 0.15f, 3.1f) - 0.5f) * WIND;
#if JITTER
    uint32_t p_left = (uint32_t)(clampf(0.25f + wind, 0, 0.6f) * 4294967295.0f);
    uint32_t p_right = (uint32_t)(clampf(0.25f - wind, 0, 0.6f) * 4294967295.0f);
#endif
    for (int y = 0; y < H - 2; y++) {
        const float *r1 = old + (y + 1) * W;
        const float *r2 = old + (y + 2) * W;
        float *out = h + y * W;
        float ny = (y + steps) * NOISE_Y;
        float height_frac = (float)y / H; /* 0 at the top */
        float top_cool = height_frac < 0.3f ? (0.3f - height_frac) * 8.0f : 0;
        /* A smooth sway that varies with height and time leans the kernel. */
        float sway = (noise2(y * 0.04f + tt * 0.5f, tt * 0.3f + 11.0f) - 0.5f) * SWAY + wind;
        float wl = 1 + sway, wr = 1 - sway;
        for (int x = 0; x < W; x++) {
#if JITTER
            uint32_t rr = xr();
            int xs = x + (rr < p_left ? 1 : (~rr) < p_right ? -1 : 0);
#else
            int xs = x;
#endif
            int xl = xs - 1, xc = xs, xrr = xs + 1;
            if (xl < 0) xl = 0;
            if (xc < 0) xc = 0;
            if (xc >= W) xc = W - 1;
            if (xrr >= W) xrr = W - 1;
            if (xl >= W) xl = W - 1;
            float v = (r1[xl] * wl + r1[xc] * 1.6f + r1[xrr] * wr + r2[xc] * 0.4f) * (1.0f / 4.0f);
            float n = noise2(x * NOISE_X, ny);
            float c = base * cool_row[x] * (COOL_FLOOR + COOL_NOISE * n * n * n + top_cool);
            v -= c;
            out[x] = v > 0 ? v : 0;
        }
    }
}

static void sparks_update(float dt) {
    /* Spawn in proportion to the width, so wide windows get more. */
    spark_budget += dt * W * 0.06f;
    while (spark_budget >= 1 && nsparks < MAX_SPARKS) {
        spark_budget -= 1;
        Spark *s = &sparks[nsparks++];
        s->x = frand() * W;
        s->y = H * (0.62f + 0.3f * frand());
        s->vx = (frand() - 0.5f) * 10;
        s->vy = -(H * (0.35f + 0.55f * frand()));
        s->max_life = s->life = 0.5f + 1.2f * frand();
    }
    if (spark_budget > 1) spark_budget = 1;
    double t = now_s();
    for (int i = 0; i < nsparks;) {
        Spark *s = &sparks[i];
        s->life -= dt;
        s->vx += (noise2(s->x * 0.05f, (float)t * 1.7f + i) - 0.5f) * 90 * dt;
        s->vy *= 1 - 0.6f * dt;
        s->x += s->vx * dt;
        s->y += s->vy * dt;
        if (s->life <= 0 || s->y < 0 || s->x < 0 || s->x >= W) {
            *s = sparks[--nsparks];
            continue;
        }
        i++;
    }
}

/* ---------- colors ---------- */

static uint8_t pal[LEVELS][3];
static char fg_code[LEVELS][20], bg_code[LEVELS][20]; /* "38;2;r;g;b" */
static int fg_len[LEVELS], bg_len[LEVELS];

static void palette_init(void) {
    static const float stops[][4] = {
        {0.00f, 9, 5, 6},      {0.10f, 38, 8, 6},     {0.22f, 105, 15, 6},
        {0.36f, 182, 40, 8},   {0.50f, 228, 92, 14},  {0.64f, 248, 145, 32},
        {0.78f, 255, 196, 80}, {0.90f, 255, 232, 160}, {1.00f, 255, 250, 228},
    };
    int n = sizeof stops / sizeof stops[0];
    for (int i = 0; i < LEVELS; i++) {
        float t = i / (float)(LEVELS - 1);
        int k = 0;
        while (k < n - 2 && t > stops[k + 1][0]) k++;
        float f = (t - stops[k][0]) / (stops[k + 1][0] - stops[k][0]);
        f = clampf(f, 0, 1);
        for (int c = 0; c < 3; c++)
            pal[i][c] = (uint8_t)lrintf(stops[k][c + 1] + (stops[k + 1][c + 1] - stops[k][c + 1]) * f);
        fg_len[i] = snprintf(fg_code[i], sizeof fg_code[i], "38;2;%d;%d;%d", pal[i][0], pal[i][1], pal[i][2]);
        bg_len[i] = snprintf(bg_code[i], sizeof bg_code[i], "48;2;%d;%d;%d", pal[i][0], pal[i][1], pal[i][2]);
    }
}

/* ---------- drawing ---------- */

static char *out;
static size_t out_len, out_cap;

static inline void put(const char *s, size_t n) {
    if (out_len + n > out_cap) {
        out_cap = (out_len + n) * 2 + 65536;
        out = realloc(out, out_cap);
        if (!out) exit(1);
    }
    memcpy(out + out_len, s, n);
    out_len += n;
}
static inline void puts_(const char *s) { put(s, strlen(s)); }

static void put_num(int v) {
    char b[12];
    int n = 0;
    do b[n++] = '0' + v % 10; while ((v /= 10));
    while (n) put(&b[--n], 1);
}

static void build_pixels(float alpha, float bright) {
    int n = W * H;
    float k = (LEVELS - 1) * bright;
    if (!INTERP) alpha = 1;
    for (int i = 0; i < n; i++) {
        float v = prev_heat[i] + (heat[i] - prev_heat[i]) * alpha;
        /* A gentle curve keeps the dim reds wide and the hot core tight. */
        v = v * (1.15f - 0.15f * v) * k;
        /* Hysteresis: a pixel repaints only when it moves most of a step,
           so values hovering on a boundary do not flicker or cost bytes. */
        if (fabsf(v - level[i]) > HYST) level[i] = v;
        int q = (int)(level[i] + 0.5f);
        px[i] = (uint8_t)(q < 0 ? 0 : q >= LEVELS ? LEVELS - 1 : q);
    }
    for (int i = 0; i < nsparks; i++) {
        const Spark *s = &sparks[i];
        int x = (int)s->x, y = (int)s->y;
        if (x < 0 || x >= W || y < 0 || y >= H) continue;
        float life = s->life / s->max_life;
        int q = (int)((0.45f + 0.55f * life) * (LEVELS - 1) * bright);
        uint8_t *p = &px[y * W + x];
        if (q > *p) *p = (uint8_t)q;
    }
}

/* Re-send only the cells that changed, choosing between the upper and lower
   half block so that most cells need one color change or none. */
static void draw(void) {
    int cfg = -1, cbg = -1, cx = -1, cy = -1;
    puts_("\033[?2026h"); /* synchronized update: no tearing where supported */
    for (int r = 0; r < rows; r++) {
        const uint8_t *top = px + (2 * r) * W, *bot = top + W;
        uint16_t *sh = shown + r * cols;
        for (int c = 0; c < cols; c++) {
            int t = top[c], b = bot[c];
            uint16_t v = (uint16_t)(t << 8 | b);
            if (sh[c] == v) continue;
            sh[c] = v;
            if (cy != r || cx != c) {
                if (cy == r && cx >= 0 && c - cx < 1000) {
                    puts_("\033[");
                    put_num(c - cx);
                    put("C", 1);
                } else {
                    puts_("\033[");
                    put_num(r + 1);
                    put(";", 1);
                    put_num(c + 1);
                    put("H", 1);
                }
            }
            const char *glyph;
            int need_fg = -1, need_bg;
            if (t == b) {
                glyph = " ";
                need_bg = t;
            } else if (cbg == t) {
                glyph = "\xe2\x96\x84"; /* lower half: fg is the bottom */
                need_fg = b;
                need_bg = t;
            } else if (cbg == b || cfg == t) {
                glyph = "\xe2\x96\x80"; /* upper half: fg is the top */
                need_fg = t;
                need_bg = b;
            } else if (cfg == b) {
                glyph = "\xe2\x96\x84";
                need_fg = b;
                need_bg = t;
            } else {
                glyph = "\xe2\x96\x80";
                need_fg = t;
                need_bg = b;
            }
            int set_fg = need_fg >= 0 && need_fg != cfg, set_bg = need_bg != cbg;
            if (set_fg || set_bg) {
                put("\033[", 2);
                if (set_fg) put(fg_code[need_fg], fg_len[need_fg]);
                if (set_fg && set_bg) put(";", 1);
                if (set_bg) put(bg_code[need_bg], bg_len[need_bg]);
                put("m", 1);
                if (set_fg) cfg = need_fg;
                if (set_bg) cbg = need_bg;
            }
            puts_(glyph);
            cx = c + 1;
            cy = r;
            if (cx >= cols) cx = -1; /* autowrap is off, but the cursor parks */
        }
    }
    puts_("\033[?2026l");
}

/* ---------- terminal ---------- */

static struct termios saved_tio;
static int have_tio;
static volatile sig_atomic_t want_quit, want_resize;

static void on_signal(int s) {
    if (s == SIGWINCH) want_resize = 1;
    else want_quit = 1;
}

static void write_all(int fd, const char *s, size_t n) {
    while (n) {
        ssize_t w = write(fd, s, n);
        if (w < 0) {
            if (errno == EINTR || errno == EAGAIN) continue;
            return;
        }
        s += w;
        n -= (size_t)w;
    }
}

static void term_restore(void) {
    static int done;
    if (done) return;
    done = 1;
    const char *s = "\033[0m\033[?7h\033[?25h\033[?1049l";
    write_all(STDOUT_FILENO, s, strlen(s));
    if (have_tio) tcsetattr(STDIN_FILENO, TCSAFLUSH, &saved_tio);
}

static void term_setup(void) {
    if (tcgetattr(STDIN_FILENO, &saved_tio) == 0) {
        struct termios t = saved_tio;
        t.c_lflag &= ~(ICANON | ECHO | ISIG | IEXTEN);
        t.c_iflag &= ~(IXON | ICRNL);
        t.c_cc[VMIN] = 0;
        t.c_cc[VTIME] = 0;
        tcsetattr(STDIN_FILENO, TCSAFLUSH, &t);
        have_tio = 1;
    }
    const char *s = "\033[?1049h\033[?25l\033[?7l\033[0m\033[2J";
    write_all(STDOUT_FILENO, s, strlen(s));
    atexit(term_restore);
}

static void term_size(int *c, int *r) {
    struct winsize ws;
    if (ioctl(STDOUT_FILENO, TIOCGWINSZ, &ws) == 0 && ws.ws_col && ws.ws_row) {
        *c = ws.ws_col;
        *r = ws.ws_row;
    } else {
        *c = 80;
        *r = 24;
    }
}

/* ---------- modes ---------- */

static int parse_size(const char *s, int *c, int *r) { return sscanf(s, "%dx%d", c, r) == 2 && *c > 0 && *r > 0; }

static int write_ppm(const char *path) {
    FILE *f = fopen(path, "wb");
    if (!f) return 1;
    const int s = 4; /* each pixel as a 4x4 block so the image is easy to see */
    fprintf(f, "P6\n%d %d\n255\n", W * s, H * s);
    for (int y = 0; y < H; y++)
        for (int k = 0; k < s; k++)
            for (int x = 0; x < W; x++)
                for (int j = 0; j < s; j++) fwrite(pal[px[y * W + x]], 1, 3, f);
    return fclose(f) != 0;
}

int main(int argc, char **argv) {
    double fps = 0, run_for = 0;
    int stats = 0;
    long bench = 0;
    const char *ppm = NULL;
    int fc = 0, fr = 0;
    const char *env = getenv("FIREPLACE_FPS");
    if (env) fps = atof(env);
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--fps") && i + 1 < argc) fps = atof(argv[++i]);
        else if (!strcmp(argv[i], "--bench") && i + 1 < argc) bench = atol(argv[++i]);
        else if (!strcmp(argv[i], "--ppm") && i + 1 < argc) ppm = argv[++i];
        else if (!strcmp(argv[i], "--stats")) stats = 1;
        else if (!strcmp(argv[i], "--seconds") && i + 1 < argc) run_for = atof(argv[++i]);
        else if (!strcmp(argv[i], "--size") && i + 1 < argc) {
            if (!parse_size(argv[++i], &fc, &fr)) {
                fputs("fireplace: --size wants COLSxROWS, like 200x50\n", stderr);
                return 2;
            }
        } else {
            fputs("usage: fireplace [--fps N] [--seconds S] [--stats] [--bench N --size WxH] [--ppm FILE --size WxH]\n", stderr);
            return 2;
        }
    }
    if (fps < 10 || fps > 500) fps = 60;
    rng ^= (uint32_t)(now_s() * 1e6);
    if (!rng) rng = 1;
    palette_init();

    if (ppm) {
        fire_init(fc ? fc : 160, fr ? fr : 45);
        for (int i = 0; i < 300; i++) sparks_update(1.0f / 60), fire_step();
        build_pixels(0.5f, 1);
        return write_ppm(ppm);
    }

    if (bench) {
        if (!fc && isatty(STDOUT_FILENO)) term_size(&fc, &fr); /* a real terminal: its own size */
        fire_init(fc ? fc : 240, fr ? fr : 60);
        double dt = 1.0 / fps, acc = 0, t0 = now_s();
        size_t bytes = 0;
        for (long f = 0; f < bench; f++) {
            acc += dt;
            while (acc >= 1.0 / sim_hz) fire_step(), acc -= 1.0 / sim_hz;
            sparks_update((float)dt);
            build_pixels((float)(acc * sim_hz), 1);
            out_len = 0;
            draw();
            bytes += out_len;
            write_all(STDOUT_FILENO, out, out_len);
        }
        double el = now_s() - t0;
        fprintf(stderr, "%dx%d cells, %ld frames at a %.0f Hz pace: %.3f ms of work per frame, %.1f KB per frame, %.1f MB/s at %.0f fps\n",
                cols, rows, bench, fps, el / bench * 1e3, bytes / 1024.0 / bench, bytes / 1048576.0 / bench * fps, fps);
        return 0;
    }

    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    sigaction(SIGWINCH, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGHUP, &sa, NULL);

    term_setup();
    int c, r;
    term_size(&c, &r);
    if (fc) c = fc, r = fr; /* --size: for timing with the output thrown away */
    fire_init(c, r);

    const double period = 1.0 / fps;
    double start = now_s(), last = start, next = start, acc = 0;
    long frames = 0, late = 0;
    size_t bytes = 0;
    while (!want_quit) {
        if (want_resize && !fc) {
            want_resize = 0;
            term_size(&c, &r);
            if (c != cols || r != rows) {
                fire_init(c, r);
                write_all(STDOUT_FILENO, "\033[0m\033[2J", 8);
            }
        }
        double t = now_s(), dt = t - last;
        if (run_for > 0 && t - start > run_for) break;
        last = t;
        if (frames && dt > period * 1.5) late++;
        if (dt > 0.1) dt = 0.1;
        acc += dt;
        int n = 0;
        while (acc >= 1.0 / sim_hz && n++ < 8) fire_step(), acc -= 1.0 / sim_hz;
        if (acc >= 1.0 / sim_hz) acc = 0;
        sparks_update((float)dt);
        float bright = clampf((float)((t - start) / 0.35), 0, 1);
        bright = bright * bright * (3 - 2 * bright);
        build_pixels((float)(acc * sim_hz), bright);
        out_len = 0;
        draw();
        write_all(STDOUT_FILENO, out, out_len);
        frames++;
        bytes += out_len;

        next += period;
        double wait = next - now_s();
        if (wait < -period) next = now_s(), wait = 0; /* fell behind: don't sprint */
        if (wait < 0) wait = 0;
        fd_set rd;
        FD_ZERO(&rd);
        FD_SET(STDIN_FILENO, &rd);
        struct timeval tv = {(time_t)wait, (suseconds_t)((wait - (time_t)wait) * 1e6)};
        int ready = select(STDIN_FILENO + 1, &rd, NULL, NULL, &tv);
        if (ready > 0) {
            char buf[64];
            (void)!read(STDIN_FILENO, buf, sizeof buf); /* eat the key so it goes nowhere */
            break;                                      /* any key, or input closed */
        }
    }
    if (stats) {
        double el = now_s() - start;
        term_restore();
        fprintf(stderr, "%dx%d cells, asked %.0f fps, got %.1f fps over %.1f s, %ld late frames, %.1f KB per frame\n",
                cols, rows, fps, frames / el, el, late, frames ? bytes / 1024.0 / frames : 0);
    }
    return 0;
}
