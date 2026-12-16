#ifndef LEAP_SPARKLE_BRIDGE_H
#define LEAP_SPARKLE_BRIDGE_H
#ifdef __cplusplus
extern "C" {
#endif
/* All calls run on the application's main thread. */
int leap_sparkle_start(void);
/* Inspect update information; this never requests installation. */
int leap_sparkle_check(void);
/* Execute precisely the candidate returned by the preceding completed check. */
int leap_sparkle_install(const char *expected_build, const char *expected_feed, const char *expected_host_build);
/* Update the idle guard; this never releases a pending restart confirmation. */
void leap_sparkle_set_installation_busy(int busy);
/* Consume the current restart token once, only while idle. Returns 1 if accepted. */
int leap_sparkle_confirm_restart(const char *token);
/* UTF-8 JSON remains valid until the next state call. */
const char *leap_sparkle_state_json(void);
#ifdef __cplusplus
}
#endif
#endif
