/* SPDX-License-Identifier: Apache-2.0 */
/* freebell-bk7258: crash recorder. See crashlog.h for the overview. CPU0 only. */
#include <common/bk_include.h>
#include "crashlog.h"

#if (CONFIG_SYS_CPU0)
#include <stdio.h>
#include <string.h>
#include <os/os.h>
#include <os/str.h>
#include <driver/flash.h>
#include "app_internal.h"
#include "night.h"     /* reset_reason_str() */
#include "policy.h"    /* applog_tail() */
#include "version.h"
#include "applog.h"    /* last: our os_printf lines go to the ring too */

#define CRASH_SLOT_A     0x3FA000u   /* the last two sectors of the writable usr_config partition (0x3EB000-0x3FC000): blank in the
                                      * stock dump, used by nothing here. The SDK's flash driver refuses writes outside the
                                      * partition table (bk_flash_partition_write_perm_check_by_addr), so these cannot be
                                      * sectors in free space. */
#define CRASH_SLOT_B     0x3FB000u
#define CRASH_MAGIC      0x43524132u /* "CRA2": 0.33.2 added the flags word (an older record is simply not valid) */
#define CRASH_STACK_WORDS 64
#define CRASH_LOG_BYTES  1200
#define KV_SEEN          "db_crash_seen"

typedef struct {
	uint32_t magic;
	uint32_t seq;
	uint32_t crc;          /* CRC-32 of every byte after this field */
	uint32_t reason, pc, ra, sp, tick_ms, free_heap;
	uint32_t flags;        /* sd_crash_flags() at the crash: bit 0 card in use, bit 1 SD job running */
	char fw[12];
	char task[16];
	uint32_t n_stack;
	uint32_t stack[CRASH_STACK_WORDS];
	uint32_t n_log;
	char log[CRASH_LOG_BYTES];
} crash_rec_t;

static crash_rec_t s_rec;          /* the crash path has no stack to spare: one static buffer, also used to read */
static uint32_t s_seq;             /* newest sequence number on flash */
static uint32_t s_next_slot = CRASH_SLOT_A;
static uint32_t s_newest_slot;     /* 0 = none */
static bool s_pending;
static volatile int s_busy;
static volatile int s_rc_erase = 99, s_rc_write = 99;   /* the flash calls' results of the last record (`crash slots`) */

extern const char *pcTaskGetName(void *task);   /* FreeRTOS; NULL = the running task */

static uint32_t crc32(const uint8_t *p, uint32_t n)
{
	uint32_t c = 0xFFFFFFFFu, i;
	int k;

	for (i = 0; i < n; i++) {
		c ^= p[i];
		for (k = 0; k < 8; k++)
			c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
	}
	return ~c;
}

static bool rec_valid(const crash_rec_t *r)
{
	return r->magic == CRASH_MAGIC && r->n_stack <= CRASH_STACK_WORDS && r->n_log < CRASH_LOG_BYTES &&
	       r->crc == crc32((const uint8_t *)r + 12, sizeof(*r) - 12);
}

/* The SDK calls this on a crash with interrupts off (BK_ASSERT, or trap_handler before its dumps): no
 * mutex, no malloc, no printing. Flash erase and write are the SDK's own (they poll, no interrupt). */
void bk_crash_record(uint32_t reason, uint32_t pc, uint32_t ra, uint32_t sp)
{
	crash_rec_t *r = &s_rec;
	uint32_t i, n;

	if (s_busy)
		return;
	s_busy = 1;
	os_memset(r, 0, sizeof(*r));
	r->magic = CRASH_MAGIC;
	r->seq = s_seq + 1;
	r->reason = reason;
	r->pc = pc;
	r->ra = ra;
	if (sp == 0)
		sp = (uint32_t)__builtin_frame_address(0);   /* assert path: our own frame, the asserting function's frames sit above it */
	r->sp = sp;
	r->tick_ms = rtos_get_time();
	r->free_heap = (uint32_t)rtos_get_free_heap_size();
	r->flags = sd_crash_flags();
	os_strlcpy(r->fw, FW_VERSION, sizeof(r->fw));
	os_strlcpy(r->task, pcTaskGetName(NULL), sizeof(r->task));
	if ((sp & 3u) == 0 && sp >= 0x20000000u && sp < 0x70000000u) {
		for (i = 0; i < CRASH_STACK_WORDS; i++)
			r->stack[i] = ((volatile uint32_t *)sp)[i];
		r->n_stack = CRASH_STACK_WORDS;
	}
	n = (uint32_t)applog_tail(r->log, sizeof(r->log), sizeof(r->log) - 1);
	r->n_log = n;
	r->crc = crc32((const uint8_t *)r + 12, sizeof(*r) - 12);
	s_rc_erase = (int)bk_flash_erase_sector(s_next_slot);
	s_rc_write = (int)bk_flash_write_bytes(s_next_slot, (const uint8_t *)r, sizeof(*r));
}

static bool slot_read(uint32_t addr)
{
	bk_flash_read_bytes(addr, (uint8_t *)&s_rec, sizeof(s_rec));
	return rec_valid(&s_rec);
}

/* Read the newest record into s_rec. */
static bool load_newest(void)
{
	return s_newest_slot && slot_read(s_newest_slot);
}

static uint32_t kv_seen(void)
{
	char v[12];

	return kv_get_str(KV_SEEN, v, sizeof(v)) ? (uint32_t)os_strtoul(v, NULL, 10) : 0;
}

/* The record in s_rec, as text lines in the RAM log (`log`, GET /log?t=): summary, stack, log tail. */
static void print_rec(const char *tag)
{
	char line[200];
	uint32_t i, j, a, b;

	os_printf("[crash] %s #%u fw %s reason 0x%x (%s) task \"%s\" at %u ms, heap %u B\r\n", tag, s_rec.seq, s_rec.fw,
		  s_rec.reason, reset_reason_str(s_rec.reason), s_rec.task, s_rec.tick_ms, s_rec.free_heap);
	os_printf("[crash] pc 0x%08x ra 0x%08x sp 0x%08x flags 0x%x%s (decode: tools/crashdecode.py with the map of fw %s)\r\n",
		  s_rec.pc, s_rec.ra, s_rec.sp, s_rec.flags, (s_rec.flags & 1u) ? " SD-IN-USE" : "", s_rec.fw);
	for (i = 0; i < s_rec.n_stack; i += 8) {
		int l = snprintf(line, sizeof(line), "[crash] stack +%03x:", i * 4);
		for (j = i; j < i + 8 && j < s_rec.n_stack; j++)
			l += snprintf(line + l, sizeof(line) - l, " %08x", s_rec.stack[j]);
		os_printf("%s\r\n", line);
	}
	os_printf("[crash] log tail (%u bytes):\r\n", s_rec.n_log);
	for (a = 0; a < s_rec.n_log;) {   /* a line at a time: one os_printf is cut at 200 characters */
		for (b = a; b < s_rec.n_log && s_rec.log[b] != '\n' && b - a < 150; b++)
			;
		os_printf("[crash] | %.*s\r\n", (int)(b - a), s_rec.log + a);
		a = b < s_rec.n_log && s_rec.log[b] == '\n' ? b + 1 : b;
	}
}

void crashlog_init(void)
{
	uint32_t a_seq = 0, b_seq = 0;
	bool a_ok, b_ok;

	a_ok = slot_read(CRASH_SLOT_A);
	if (a_ok)
		a_seq = s_rec.seq;
	b_ok = slot_read(CRASH_SLOT_B);
	if (b_ok)
		b_seq = s_rec.seq;
	if (!a_ok && !b_ok) {
		os_memset(&s_rec, 0, sizeof(s_rec));
		return;
	}
	if (a_ok && (!b_ok || a_seq >= b_seq)) {
		s_newest_slot = CRASH_SLOT_A;
		s_seq = a_seq;
		s_next_slot = CRASH_SLOT_B;
	} else {
		s_newest_slot = CRASH_SLOT_B;
		s_seq = b_seq;
		s_next_slot = CRASH_SLOT_A;
	}
	if (load_newest() && s_seq > kv_seen()) {
		s_pending = true;
		print_rec("NEW");
		if (s_rec.flags & 1u)   /* it died with the microSD card mounted, present or powered: stop automatic saves until `sd reset` */
			sd_trip_for_crash(s_rec.seq);
	}
}

bool crashlog_pending(void)
{
	return s_pending;
}

void crashlog_post(void)
{
	char json[240], v[12];
	int st;

	if (!s_pending || !load_newest())
		return;
	snprintf(json, sizeof(json),
		 "{\"event\":\"crash\",\"fw\":\"" FW_VERSION "\",\"c_fw\":\"%s\",\"c_pc\":\"%08x\",\"c_ra\":\"%08x\","
		 "\"c_reason\":%u,\"c_task\":\"%s\",\"c_seq\":%u,\"c_up_s\":%u,\"c_sd\":%u}",
		 s_rec.fw, s_rec.pc, s_rec.ra, s_rec.reason, s_rec.task, s_rec.seq, s_rec.tick_ms / 1000, s_rec.flags & 3u);
	st = net_post(json);
	os_printf("[crash] report -> %d\r\n", st);
	if (st >= 200 && st < 300) {
		snprintf(v, sizeof(v), "%u", s_rec.seq);
		kv_set_str(KV_SEEN, v);
		s_pending = false;
	}
}

static void assert_task(beken_thread_arg_t arg)
{
	volatile int zero = 0;

	rtos_delay_milliseconds(500);   /* let the TCP reply go out first */
	os_printf("[crash] test: BK_ASSERT\r\n");
	BK_ASSERT(zero != 0);           /* the SDK macro: print, bk_reboot_ex(RESET_SOURCE_CRASH_ASSERT) */
	rtos_delete_thread(NULL);
}

void cli_crash_cmd(CLI_ARGS)
{
	beken_thread_t t;

	if (argc >= 2 && os_strcmp(argv[1], "clear") == 0) {
		bk_flash_erase_sector(CRASH_SLOT_A);
		bk_flash_erase_sector(CRASH_SLOT_B);
		kv_set_str(KV_SEEN, "0");
		s_seq = 0;
		s_newest_slot = 0;
		s_next_slot = CRASH_SLOT_A;
		s_pending = false;
		REPLY("[crash] both record sectors erased\r\n");
	} else if (argc >= 2 && os_strcmp(argv[1], "dump") == 0) {
		if (!load_newest()) {
			REPLY("[crash] no record\r\n");
			return;
		}
		print_rec("DUMP");
		REPLY("[crash] #%u written to the log: `log` or GET /log?t=TOKEN\r\n", s_rec.seq);
	} else if (argc >= 2 && os_strcmp(argv[1], "slots") == 0) {
		uint32_t a[2] = {CRASH_SLOT_A, CRASH_SLOT_B}, i;

		for (i = 0; i < 2; i++) {
			bk_flash_read_bytes(a[i], (uint8_t *)&s_rec, sizeof(s_rec));
			REPLY("[crash] slot %c 0x%x: magic %08x seq %u crc %08x (computed %08x) %s | ", 'A' + i, a[i], s_rec.magic, s_rec.seq, s_rec.crc,
			      crc32((const uint8_t *)&s_rec + 12, sizeof(s_rec) - 12), rec_valid(&s_rec) ? "VALID" : "no");
		}
		REPLY("\r\nnext slot 0x%x seq %u, last hook: erase %d write %d (99 = never ran), size %u\r\n", s_next_slot, s_seq, s_rc_erase, s_rc_write,
		      (unsigned)sizeof(s_rec));
	} else if (argc >= 2 && os_strcmp(argv[1], "testwrite") == 0) {
		s_busy = 0;
		bk_crash_record(RESET_SOURCE_CRASH_ASSERT, 0x11111111u, 0x22222222u, 0);   /* the hook, from a task with interrupts on */
		s_busy = 0;
		REPLY("[crash] testwrite: erase %d write %d (then `crash slots`; `reboot` makes it a record)\r\n", s_rc_erase, s_rc_write);
	} else if (argc >= 2 && os_strcmp(argv[1], "assert") == 0) {
		REPLY("[crash] BK_ASSERT test in 0.5 s (counts as a crash reset: rescue mode after 3 in a row)\r\n");
		rtos_create_thread(&t, BEKEN_APPLICATION_PRIORITY, "asserttest", assert_task, 2048, NULL);
	} else if (argc < 2 || os_strcmp(argv[1], "status") == 0) {
		if (!load_newest()) {
			REPLY("[crash] no record (a crash is recorded in flash: assert, illegal instruction, data abort; not a watchdog bite)\r\n");
			return;
		}
		REPLY("[crash] #%u fw %s reason 0x%x (%s) task \"%s\" up %u s | pc 0x%08x ra 0x%08x sp 0x%08x | sd %u | %s | `crash dump` = stack + log tail into the log\r\n",
		      s_rec.seq, s_rec.fw, s_rec.reason, reset_reason_str(s_rec.reason), s_rec.task, s_rec.tick_ms / 1000,
		      s_rec.pc, s_rec.ra, s_rec.sp, s_rec.flags & 3u, s_pending ? "not reported yet" : "reported");
	} else {
		REPLY("crash [status] | dump | clear | assert | slots | testwrite\r\n");
	}
}
#endif /* CONFIG_SYS_CPU0 */
