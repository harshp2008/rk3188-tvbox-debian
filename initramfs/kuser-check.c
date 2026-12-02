/*
 * kuser-check - does this kernel provide the ARM "kuser helpers"?
 *
 * Test 6 of the KIUI-3188 build. The kuser helpers are small routines the
 * kernel maps read-only at fixed addresses at the top of the vector page
 * (Documentation/arch/arm/kernel_user_helpers.rst):
 *   0xffff0ffc  __kuser_helper_version (int)
 *   0xffff0fe0  __kuser_get_tls
 *   0xffff0fc0  __kuser_cmpxchg
 *   0xffff0fa0  __kuser_memory_barrier
 * With CONFIG_KUSER_HELPERS off (test 1..5) a program that touches them is
 * killed by SIGSEGV and dmesg says "CONFIG_KUSER_HELPERS disabled at
 * 0xffff0ffc". This program reads the version and calls get_tls, cmpxchg
 * and the memory barrier once each, then prints one line and exits 0.
 * Without the helpers it dies with "Segmentation fault" (shell rc 139).
 *
 * Freestanding (no libc): raw write/exit_group syscalls, a few hundred
 * bytes. Build: tools/build-debugkit.sh. Read only; changes nothing.
 */

#define KUSER_VERSION	(*(const volatile int *)0xffff0ffc)

typedef void *(kuser_get_tls_t)(void);
typedef int (kuser_cmpxchg_t)(int oldval, int newval, volatile int *ptr);
typedef void (kuser_dmb_t)(void);

#define kuser_get_tls	(*(kuser_get_tls_t *)0xffff0fe0)
#define kuser_cmpxchg	(*(kuser_cmpxchg_t *)0xffff0fc0)
#define kuser_dmb	(*(kuser_dmb_t *)0xffff0fa0)

static long sys3(long nr, long a, long b, long c)
{
	register long r7 __asm__("r7") = nr;
	register long r0 __asm__("r0") = a;
	register long r1 __asm__("r1") = b;
	register long r2 __asm__("r2") = c;

	__asm__ volatile("svc 0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2) : "memory");
	return r0;
}

static unsigned int slen(const char *s)
{
	unsigned int n = 0;

	while (s[n])
		n++;
	return n;
}

static void out(const char *s)
{
	sys3(4 /* write */, 1, (long)s, slen(s));
}

/* hexadecimal: no division, so no libgcc helper is needed */
static void out_hex(unsigned int v)
{
	char b[11];
	int i;

	b[0] = '0';
	b[1] = 'x';
	for (i = 0; i < 8; i++)
		b[2 + i] = "0123456789abcdef"[(v >> (28 - 4 * i)) & 0xf];
	b[10] = 0;
	out(b);
}

static volatile int word = 5;

int kuser_main(void)
{
	int version = KUSER_VERSION;
	int rc = 0;

	out("kuser helpers: version ");
	out_hex((unsigned int)version);

	(void)kuser_get_tls();
	out(", get_tls ok");

	kuser_dmb();
	out(", dmb ok");

	if (version >= 2) {
		/* returns 0 when *ptr was oldval and newval was stored */
		if (kuser_cmpxchg(5, 7, &word) == 0 && word == 7 &&
		    kuser_cmpxchg(5, 9, &word) != 0 && word == 7) {
			out(", cmpxchg ok");
		} else {
			out(", cmpxchg WRONG");
			rc = 1;
		}
	}
	out(rc ? " - FAIL\n" : " - OK\n");
	return rc;
}

void __attribute__((noreturn, used)) _start(void)
{
	sys3(248 /* exit_group */, kuser_main(), 0, 0);
	for (;;)
		;
}
