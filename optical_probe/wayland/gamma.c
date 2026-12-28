/* Own one Wayland output's gamma ramps until disconnected. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include "gamma.h"

static struct zwlr_gamma_control_manager_v1 *manager;
static struct wl_output *target;
static const char *connector;
static uint16_t lut[256][3];

static void output_name(void *data, struct wl_output *out, const char *name) {
    if (!strcmp(connector, name)) {
        if (target && target != out)
            exit(2);
        target = out;
    }
}
static void geometry(void *d, struct wl_output *o, int32_t x, int32_t y, int32_t w, int32_t h,
                     int32_t s, const char *make, const char *model, int32_t t) {}
static void mode(void *d, struct wl_output *o, uint32_t f, int32_t w, int32_t h, int32_t r) {}
static void done(void *d, struct wl_output *o) {}
static void scale(void *d, struct wl_output *o, int32_t s) {}
static void description(void *d, struct wl_output *o, const char *desc) {}
static const struct wl_output_listener outputs = {geometry, mode, done, scale, output_name, description};

static void global(void *data, struct wl_registry *reg, uint32_t id, const char *type, uint32_t ver) {
    if (!strcmp(type, wl_output_interface.name) && ver >= 4) {
        struct wl_output *out = wl_registry_bind(reg, id, &wl_output_interface, 4);
        wl_output_add_listener(out, &outputs, NULL);
    } else if (!strcmp(type, zwlr_gamma_control_manager_v1_interface.name)) {
        manager = wl_registry_bind(reg, id, &zwlr_gamma_control_manager_v1_interface, 1);
    }
}
static void removed(void *data, struct wl_registry *reg, uint32_t id) {}
static const struct wl_registry_listener registry = {global, removed};

static void ramp(void *data, struct zwlr_gamma_control_v1 *control, uint32_t n) {
    if (n < 2 || n > 65536)
        exit(2);
    size_t len = n * 3 * sizeof(uint16_t);
    int fd = memfd_create("itek-sdr", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, len) < 0)
        exit(2);
    uint16_t *p = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED)
        exit(2);
    for (unsigned c = 0; c < 3; c++) {
        for (unsigned i = 0; i < n; i++) {
            double pos = i * 255.0 / (n - 1);
            int k = pos < 255 ? (int)pos : 254;
            p[c*n+i] = lut[k][c] + (pos-k)*(lut[k+1][c]-lut[k][c]) + .5;
        }
    }
    munmap(p, len);
    zwlr_gamma_control_v1_set_gamma(control, fd);
    close(fd);
    fprintf(stderr, "%s: requested %u SDR ramp entries per channel\n", connector, n);
}
static void failed(void *data, struct zwlr_gamma_control_v1 *control) {
    fprintf(stderr, "%s: gamma control unavailable or revoked\n", connector);
    exit(1);
}
static const struct zwlr_gamma_control_v1_listener events = {ramp, failed};

int main(int argc, char **argv) {
    if (argc != 2 || fread(lut, 1, sizeof(lut), stdin) != sizeof(lut))
        return 2;
    connector = argv[1];
    struct wl_display *display = wl_display_connect(NULL);
    if (!display)
        return 1;
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry, NULL);
    if (wl_display_roundtrip(display) < 0 || wl_display_roundtrip(display) < 0 || !manager || !target) {
        fprintf(stderr, "No gamma protocol or matching Wayland output\n");
        return 1;
    }
    struct zwlr_gamma_control_v1 *control = zwlr_gamma_control_manager_v1_get_gamma_control(manager, target);
    zwlr_gamma_control_v1_add_listener(control, &events, NULL);
    while (wl_display_dispatch(display) >= 0) {}
    return 1;
}
