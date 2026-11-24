/* SPDX-License-Identifier: Apache-2.0 */
/* freebell-bk7258: crash recorder, so a crash can be read over the air (no UART). */
/* The SDK calls bk_crash_record() (patch 0014) on every crash-type reset it raises itself: a failed
 * BK_ASSERT, an illegal instruction, a data abort. It writes the reason, the call site, 64 words of the
 * stack and the tail of the RAM log into one of two spare flash sectors (0x3FA000 / 0x3FB000, the end of
 * the usr_config partition, blank in the stock image and used by nothing; the newer record wins, the other sector is erased next).
 * After the reboot crashlog_init() prints the record into the RAM log (`log`, GET /log?t=) and the
 * reporter sends one "crash" event to Home Assistant. tools/crashdecode.py turns the addresses into
 * function names with the build's app.nm. A watchdog bite or a supply dip leaves no record: no code runs.
 *
 * Only compiled for CPU0 (the file is listed for every core; the body is guarded). */
#pragma once

#include <stdint.h>
#include <stdbool.h>

void crashlog_init(void);                 /* first thing after the log is up: read both sectors, print a new record */
bool crashlog_pending(void);              /* a record that was not sent to Home Assistant yet */
void crashlog_post(void);                 /* send the "crash" event if one is pending (needs Wi-Fi), then mark it sent */
void cli_crash_cmd(char *pcWriteBuffer, int xWriteBufferLen, int argc, char **argv);
