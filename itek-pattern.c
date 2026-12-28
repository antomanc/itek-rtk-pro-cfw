/* SDR patterns and paced Wayland frames. Escape always exits. No DDC writes. */
#include <SDL.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

static void box(SDL_Renderer *r, int x, int y, int w, int h, int level) {
  SDL_Rect a = {x, y, w, h};
  SDL_SetRenderDrawColor(r, level, level, level, 255);
  SDL_RenderFillRect(r, &a);
}
static void levels(SDL_Renderer *r, int w, int h) {
  box(r, 0, 0, w, h, 34);
  for (int i = 0; i < 256; i++)
    box(r, i * w / 256, h * 4 / 10, (i + 1) * w / 256 - i * w / 256, h / 5, i);
  box(r, 0, 0, w, h * 4 / 10, 0);
  box(r, 0, h * 6 / 10, w, h * 4 / 10, 255);
  for (int i = 0; i < 16; i++) {
    box(r, i * w / 16 + w / 128, h / 12, w * 3 / 64, h / 4, i);
    box(r, i * w / 16 + w / 128, h * 2 / 3, w * 3 / 64, h / 4, 240 + i);
  }
}
static void motion(SDL_Renderer *r, int w, int h, double t) {
  int x = (int)(t * 960) % (w + 300) - 150;
  const int base[] = {18, 70, 128, 200, 235};
  for (int i = 0; i < 5; i++) {
    int y = i * h / 5;
    box(r, 0, y, w, h / 5 + 1, base[i]);
    box(r, x - 100, y + h / 20, 72, h / 10, 5);
    box(r, x + 28, y + h / 20, 72, h / 10, 250);
    for (int j = -2; j <= 2; j++)
      box(r, x + j * 8, y + h / 20, 3, h / 10, 255 - base[i]);
  }
}
int main(int argc, char **argv) {
  const char *test = argc > 1 ? argv[1] : "vrr";
  int vrr = !strcmp(test, "vrr"), still = !strcmp(test, "levels");
  if (!vrr && !still && strcmp(test, "motion"))
    return 2;
  if (SDL_Init(SDL_INIT_VIDEO) < 0)
    goto bad;
  int display = 0;
  for (int i = 0; i < SDL_GetNumVideoDisplays(); i++) {
    SDL_DisplayMode m;
    if (!SDL_GetCurrentDisplayMode(i, &m) && m.w == 2560 && m.h == 1440) {
      display = i;
      break;
    }
  }
  int pos = SDL_WINDOWPOS_CENTERED_DISPLAY(display);
  SDL_Window *win = SDL_CreateWindow("iTek display test", pos, pos, 960, 540,
                                     SDL_WINDOW_FULLSCREEN_DESKTOP |
                                         SDL_WINDOW_ALLOW_HIGHDPI);
  if (!win)
    goto bad;
  SDL_Renderer *r = SDL_CreateRenderer(
      win, -1,
      SDL_RENDERER_ACCELERATED | (vrr ? 0 : SDL_RENDERER_PRESENTVSYNC));
  if (!r)
    goto bad;
  SDL_ShowCursor(SDL_DISABLE);
  double freq = SDL_GetPerformanceFrequency(),
         start = SDL_GetPerformanceCounter() / freq, next = start;
  int last = -1, frames = 0;
  const int rates[] = {90, 180, 120};
  for (;;) {
    SDL_Event e;
    while (SDL_PollEvent(&e)) {
      if (e.type == SDL_QUIT ||
          (e.type == SDL_KEYDOWN && e.key.keysym.sym == SDLK_ESCAPE) ||
          (e.type == SDL_WINDOWEVENT &&
           e.window.event == SDL_WINDOWEVENT_FOCUS_LOST))
        goto done;
    }
    double now = SDL_GetPerformanceCounter() / freq, t = now - start;
    if (t >= (vrr ? 12 : 60))
      break;
    int segment = vrr ? (int)(t / 4) : 0;
    if (segment != last) {
      if (vrr) {
        printf("Target %d FPS, previous segment %d frames\n", rates[segment],
               frames);
        fflush(stdout);
      }
      last = segment;
      frames = 0;
    }
    int w, h;
    SDL_GetRendererOutputSize(r, &w, &h);
    if (still)
      levels(r, w, h);
    else
      motion(r, w, h, t);
    SDL_RenderPresent(r);
    frames++;
    if (still)
      SDL_Delay(50);
    if (vrr) {
      next += 1.0 / rates[segment];
      now = SDL_GetPerformanceCounter() / freq;
      if (now - next > .1)
        next = now;
      if (next - now > .0015)
        SDL_Delay((Uint32)((next - now) * 1000 - 1));
      while (SDL_GetPerformanceCounter() / freq < next) {
      }
    }
  }
done:
  SDL_DestroyRenderer(r);
  SDL_DestroyWindow(win);
  SDL_Quit();
  return 0;
bad:
  fprintf(stderr, "%s\n", SDL_GetError());
  SDL_Quit();
  return 1;
}
