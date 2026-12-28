/* SDR patch renderer. One RGB triple in, one acknowledgement after presentation. */
#include <SDL.h>
#include <poll.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
  if (SDL_Init(SDL_INIT_VIDEO) != 0) goto error;
  int display = -1;
  for (int i = 0; i < SDL_GetNumVideoDisplays(); i++) {
    SDL_DisplayMode m;
    if (!SDL_GetCurrentDisplayMode(i, &m) && m.w == 2560 && m.h == 1440) {
      if (display != -1) return 2;
      display = i;
    }
  }
  if (display == -1) return 2;
  int pos = SDL_WINDOWPOS_CENTERED_DISPLAY(display);
  SDL_Window *w = SDL_CreateWindow("iTek RAW", pos, pos, 2560, 1440,
      SDL_WINDOW_FULLSCREEN_DESKTOP | SDL_WINDOW_ALLOW_HIGHDPI);
  if (!w) goto error;
  SDL_Renderer *r = SDL_CreateRenderer(w, -1, SDL_RENDERER_PRESENTVSYNC);
  if (!r) goto error;
  SDL_ShowCursor(SDL_DISABLE);
  struct pollfd input = {STDIN_FILENO, POLLIN, 0};
  setvbuf(stdin, NULL, _IONBF, 0);
  for (;;) {
    SDL_Event e;
    while (SDL_PollEvent(&e)) {
      if (e.type == SDL_QUIT || (e.type == SDL_KEYDOWN && e.key.keysym.sym == SDLK_ESCAPE)
          || (e.type == SDL_WINDOWEVENT && e.window.event == SDL_WINDOWEVENT_FOCUS_LOST))
        goto done;
    }
    if (poll(&input, 1, 25) <= 0) continue;
    char line[80];
    int red, green, blue;
    if (!fgets(line, sizeof(line), stdin) || sscanf(line, "%d%d%d", &red, &green, &blue) != 3)
      break;
    if (SDL_GetWindowDisplayIndex(w) != display) goto error;
    int width, height;
    if (SDL_GetRendererOutputSize(r, &width, &height)) goto error;
    SDL_Rect patch = {width / 5, height / 5, width * 3 / 5, height * 3 / 5};
    SDL_SetRenderDrawColor(r, 48, 48, 48, 255);
    SDL_RenderClear(r);
    SDL_SetRenderDrawColor(r, red, green, blue, 255);
    SDL_RenderFillRect(r, &patch);
    SDL_RenderPresent(r);
    puts("ok");
    fflush(stdout);
  }
done:
  SDL_DestroyRenderer(r);
  SDL_DestroyWindow(w);
  SDL_Quit();
  return 0;
error:
  fprintf(stderr, "SDL: %s\n", SDL_GetError());
  SDL_Quit();
  return 1;
}
