// Native test harness for firmware/TrafficMindFirmware/tm_core.h.
// Reads commands on stdin, writes device frames on stdout.
//   !T <ms>   advance virtual clock to <ms> (calls update every 50 ms) - prints emitted frames
//   !BOOT     re-initialise the core at the current virtual time (simulates reset)
//   !PINS     prints "#PINS <NSEW> <MODE>" from the real output state
//   !CFG t a r  set firmware config directly (timeout, amber, allred) in ms
//   anything else is fed to the firmware as one received line.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include "../TrafficMindFirmware/tm_core.h"

static tmind::Core core;
static uint32_t now = 0;
static char out[128];

static void flush() {
  if (out[0]) { fputs(out, stdout); fflush(stdout); }
}

static void pins() {
  const uint8_t* s = core.state();
  char st[5];
  for (int i = 0; i < 4; i++) st[i] = s[i] == tmind::R ? 'R' : s[i] == tmind::A ? 'A' : 'G';
  st[4] = 0;
  const char* m = core.mode() == tmind::SAFE ? "SAFE" : core.mode() == tmind::RUN ? "RUN" : "ESTOP";
  printf("#PINS %s %s\n", st, m);
  fflush(stdout);
}

int main() {
  core.begin(now);
  core.update(now, out, sizeof(out));
  flush();
  std::string line;
  char buf[512];
  while (fgets(buf, sizeof(buf), stdin)) {
    line.assign(buf);
    while (!line.empty() && (line.back() == '\n' || line.back() == '\r')) line.pop_back();
    if (line.empty()) continue;
    if (line[0] == '!') {
      if (line.rfind("!T ", 0) == 0) {
        uint32_t target = (uint32_t)strtoul(line.c_str() + 3, nullptr, 10);
        while (now < target) {
          now = (target - now > 50) ? now + 50 : target;
          core.update(now, out, sizeof(out));
          flush();
        }
      } else if (line == "!BOOT") {
        core.begin(now);
        core.update(now, out, sizeof(out));
        flush();
      } else if (line == "!PINS") {
        pins();
      } else if (line.rfind("!CFG ", 0) == 0) {
        unsigned t, a, r;
        if (sscanf(line.c_str() + 5, "%u %u %u", &t, &a, &r) == 3) {
          core.cfg.timeoutMs = t; core.cfg.minAmberMs = a; core.cfg.minAllRedMs = r;
        }
      }
      continue;
    }
    core.handleLine(line.c_str(), now, out, sizeof(out));
    flush();
  }
  return 0;
}
