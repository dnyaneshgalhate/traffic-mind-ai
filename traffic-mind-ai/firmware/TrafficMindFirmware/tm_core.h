// Traffic Mind firmware core - protocol TM1.
// Pure C++ (no Arduino headers) so the exact same logic is compiled natively for tests.
// The device owns ONLY the physical output state machine and its safety checks.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace tmind {

enum Color : uint8_t { R = 0, A = 1, G = 2 };
enum Mode : uint8_t { SAFE = 0, RUN = 1, ESTOP = 2 };

static const char* FW_VERSION = "1.0.0";
static const char* PROTO = "TM1";
static const uint8_t N_APP = 4;  // order: N, S, E, W

// axis of approach index: N,S -> 0 ; E,W -> 1
static inline uint8_t axisOf(uint8_t i) { return i < 2 ? 0 : 1; }

struct Config {
  uint32_t timeoutMs = 3000;   // loss-of-communication watchdog
  uint32_t minAmberMs = 800;   // minimum amber before red
  uint32_t minAllRedMs = 800;  // minimum clearance before a crossing green
  uint32_t safeAmberMs = 2000; // amber duration used while failing safe
};

class Core {
 public:
  Config cfg;

  void begin(uint32_t now) {
    mode_ = SAFE;
    for (uint8_t i = 0; i < N_APP; i++) { cur_[i] = R; since_[i] = now; }
    lastActive_[0] = lastActive_[1] = now;  // boot counts as "just active": full dwell first
    lastRx_ = now;
    lastHb_ = now;
    helloPending_ = true;
    failsafe_ = false;
    badStreak_ = 0;
  }

  // Handle one received line (no trailing newline). Writes a complete frame (with \n) to out.
  void handleLine(const char* line, uint32_t now, char* out, size_t outLen) {
    out[0] = 0;
    char body[72];
    uint16_t seq = 0;
    if (!verify(line, body, sizeof(body))) {
      noteBad(now);
      nak(0, "?", errSum_ ? "BADSUM" : "BADFRAME", out, outLen);
      return;
    }
    // split body by commas
    char* f[8];
    uint8_t nf = 0;
    f[nf++] = body;
    for (char* p = body; *p && nf < 8; p++)
      if (*p == ',') { *p = 0; f[nf++] = p + 1; }
    if (nf < 3) { noteBad(now); nak(0, "?", "BADFRAME", out, outLen); return; }
    if (strcmp(f[0], PROTO) != 0) { noteBad(now); nak(0, "?", "BADVER", out, outLen); return; }
    seq = (uint16_t)atoiSafe(f[1]);
    const char* cmd = f[2];
    badStreak_ = 0;
    lastRx_ = now;

    if (!strcmp(cmd, "PING") || !strcmp(cmd, "STAT")) {
      ack(seq, cmd, out, outLen);
    } else if (!strcmp(cmd, "CFG")) {
      if (nf != 6) { nak(seq, cmd, "BADARGS", out, outLen); return; }
      long t = atoiSafe(f[3]), a = atoiSafe(f[4]), r = atoiSafe(f[5]);
      if (t < 500 || t > 30000 || a < 300 || a > 10000 || r < 300 || r > 10000) {
        nak(seq, cmd, "BADARGS", out, outLen); return;
      }
      cfg.timeoutMs = t; cfg.minAmberMs = a; cfg.minAllRedMs = r;
      ack(seq, cmd, out, outLen);
    } else if (!strcmp(cmd, "ESTOP")) {
      for (uint8_t i = 0; i < N_APP; i++) setColor(i, R, now);
      mode_ = ESTOP; failsafe_ = false;
      ack(seq, cmd, out, outLen);
    } else if (!strcmp(cmd, "RESET")) {
      if (mode_ == ESTOP) {
        mode_ = SAFE;
        lastActive_[0] = lastActive_[1] = now;  // enforce a fresh all-red dwell
      }
      ack(seq, cmd, out, outLen);
    } else if (!strcmp(cmd, "SET")) {
      if (nf != 4) { nak(seq, cmd, "BADARGS", out, outLen); return; }
      handleSet(seq, f[3], now, out, outLen);
    } else {
      nak(seq, cmd, "UNKNOWN", out, outLen);
    }
  }

  // Call frequently. Handles watchdog, fail-safe sequencing, emits HELLO/HB frames.
  void update(uint32_t now, char* out, size_t outLen) {
    out[0] = 0;
    for (uint8_t ax = 0; ax < 2; ax++)
      for (uint8_t i = 0; i < N_APP; i++)
        if (axisOf(i) == ax && cur_[i] != R) lastActive_[ax] = now;

    if (mode_ == RUN && (uint32_t)(now - lastRx_) > cfg.timeoutMs) {
      enterFailsafe(now);  // loss of communication
    }
    if (failsafe_) stepFailsafe(now);

    if (helloPending_) {
      helloPending_ = false;
      frame(out, outLen, 0, "HELLO", FW_VERSION, PROTO, modeStr());
    } else if ((uint32_t)(now - lastHb_) >= 1000) {
      lastHb_ = now;
      char st[5]; stateStr(st);
      char up[12]; snprintf(up, sizeof(up), "%lu", (unsigned long)(now / 1000));
      char b[40]; snprintf(b, sizeof(b), "%s,%s,%s", st, modeStr(), up);
      frameRaw(out, outLen, 0, "HB", b);
    }
  }

  const uint8_t* state() const { return cur_; }
  Mode mode() const { return mode_; }
  bool failsafeActive() const { return failsafe_; }

 private:
  uint8_t cur_[N_APP];
  uint32_t since_[N_APP];
  uint32_t lastActive_[2];
  uint32_t lastRx_ = 0, lastHb_ = 0;
  Mode mode_ = SAFE;
  bool helloPending_ = false, failsafe_ = false, errSum_ = false;
  uint8_t badStreak_ = 0;

  static long atoiSafe(const char* s) {
    long v = 0; bool any = false;
    while (*s >= '0' && *s <= '9') { v = v * 10 + (*s - '0'); s++; any = true; if (v > 1000000) break; }
    return any ? v : -1;
  }
  const char* modeStr() const { return mode_ == SAFE ? "SAFE" : mode_ == RUN ? "RUN" : "ESTOP"; }
  void stateStr(char* s) const {
    for (uint8_t i = 0; i < N_APP; i++) s[i] = cur_[i] == R ? 'R' : cur_[i] == A ? 'A' : 'G';
    s[4] = 0;
  }
  void setColor(uint8_t i, uint8_t c, uint32_t now) {
    if (cur_[i] != c) { cur_[i] = c; since_[i] = now; }
  }

  bool verify(const char* line, char* body, size_t bodyLen) {
    errSum_ = false;
    size_t n = strlen(line);
    if (n < 8 || line[0] != '$') return false;
    const char* star = strrchr(line, '*');
    if (!star || (size_t)(star - line) < 2 || strlen(star) != 3) return false;
    size_t blen = (size_t)(star - line) - 1;
    if (blen >= bodyLen) return false;
    memcpy(body, line + 1, blen); body[blen] = 0;
    uint8_t cs = 0;
    for (size_t i = 0; i < blen; i++) cs ^= (uint8_t)body[i];
    char want[3]; snprintf(want, sizeof(want), "%02X", cs);
    char got[3] = { (char)((star[1] >= 'a' && star[1] <= 'f') ? star[1] - 32 : star[1]),
                    (char)((star[2] >= 'a' && star[2] <= 'f') ? star[2] - 32 : star[2]), 0 };
    if (strcmp(want, got) != 0) { errSum_ = true; return false; }
    return true;
  }

  void noteBad(uint32_t now) {
    if (++badStreak_ >= 3 && mode_ == RUN) enterFailsafe(now);
  }

  void enterFailsafe(uint32_t now) {
    if (mode_ == ESTOP) return;
    mode_ = SAFE;
    failsafe_ = true;
    (void)now;
  }

  void stepFailsafe(uint32_t now) {
    bool allRed = true;
    for (uint8_t i = 0; i < N_APP; i++) {
      if (cur_[i] == G) setColor(i, A, now);
      if (cur_[i] == A && (uint32_t)(now - since_[i]) >= cfg.safeAmberMs) setColor(i, R, now);
      if (cur_[i] != R) allRed = false;
    }
    if (allRed) failsafe_ = false;
  }

  // returns nullptr if allowed, else NAK reason. *fail set if violation is a safety violation.
  const char* validate(const uint8_t* nw, uint32_t now, bool* fail) const {
    *fail = false;
    for (uint8_t i = 0; i < N_APP; i++)
      if (nw[i] == G)
        for (uint8_t j = 0; j < N_APP; j++)
          if (axisOf(i) != axisOf(j) && (nw[j] == G || nw[j] == A)) { *fail = true; return "CONFLICT"; }
    const char* pending = nullptr;
    for (uint8_t i = 0; i < N_APP; i++) {
      uint8_t p = cur_[i], n = nw[i];
      if (p == n) continue;
      if (p == G && n == A) continue;
      if (p == A && n == R) {
        if ((uint32_t)(now - since_[i]) < cfg.minAmberMs) pending = "AMBER_PENDING";
        continue;
      }
      if (p == R && n == G) {
        for (uint8_t j = 0; j < N_APP; j++)
          if (axisOf(i) != axisOf(j) && (cur_[j] != R || nw[j] != R)) { *fail = true; return "INTERLOCK"; }
        uint8_t other = axisOf(i) == 0 ? 1 : 0;
        if ((uint32_t)(now - lastActive_[other]) < cfg.minAllRedMs) pending = "ALLRED_PENDING";
        continue;
      }
      *fail = true;
      return "BAD_TRANSITION";
    }
    return pending;
  }

  void handleSet(uint16_t seq, const char* arg, uint32_t now, char* out, size_t outLen) {
    if (mode_ == ESTOP) { nak(seq, "SET", "ESTOP", out, outLen); return; }
    if (strlen(arg) != 4) { nak(seq, "SET", "BADARGS", out, outLen); return; }
    uint8_t nw[N_APP];
    for (uint8_t i = 0; i < N_APP; i++) {
      char c = arg[i];
      if (c == 'R') nw[i] = R; else if (c == 'A') nw[i] = A; else if (c == 'G') nw[i] = G;
      else { nak(seq, "SET", "BADARGS", out, outLen); return; }
    }
    bool fail = false;
    const char* why = validate(nw, now, &fail);
    if (why) {
      nak(seq, "SET", why, out, outLen);
      if (fail) enterFailsafe(now);  // safety violation from host: fall to safe state
      return;
    }
    for (uint8_t i = 0; i < N_APP; i++) setColor(i, nw[i], now);
    if (mode_ == SAFE) { mode_ = RUN; failsafe_ = false; }
    ack(seq, "SET", out, outLen);
  }

  void frameRaw(char* out, size_t outLen, uint16_t seq, const char* type, const char* args) {
    char body[64];
    if (args && args[0]) snprintf(body, sizeof(body), "%s,%u,%s,%s", PROTO, (unsigned)seq, type, args);
    else snprintf(body, sizeof(body), "%s,%u,%s", PROTO, (unsigned)seq, type);
    uint8_t cs = 0;
    for (const char* p = body; *p; p++) cs ^= (uint8_t)*p;
    snprintf(out, outLen, "$%s*%02X\n", body, cs);
  }
  void frame(char* out, size_t outLen, uint16_t seq, const char* type, const char* a, const char* b, const char* c) {
    char args[40]; snprintf(args, sizeof(args), "%s,%s,%s", a, b, c);
    frameRaw(out, outLen, seq, type, args);
  }
  void ack(uint16_t seq, const char* cmd, char* out, size_t outLen) {
    char st[5]; stateStr(st);
    char args[32]; snprintf(args, sizeof(args), "%s,%s,%s", cmd, st, modeStr());
    frameRaw(out, outLen, seq, "ACK", args);
  }
  void nak(uint16_t seq, const char* cmd, const char* reason, char* out, size_t outLen) {
    char args[32]; snprintf(args, sizeof(args), "%s,%s", cmd, reason);
    frameRaw(out, outLen, seq, "NAK", args);
  }
};

}  // namespace tmind
