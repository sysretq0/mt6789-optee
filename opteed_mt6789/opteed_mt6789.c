/* SPDX-License-Identifier: BSD-3-Clause */
/*
 * Compact TF-A OP-TEE Dispatcher (opteed) drop-in replacement for MT6789
 * BL31 v2.4 (0x48200000), overwriting the dead tbase RX range
 * (0x4821c2dc..0x4821cdac) while keeping all MTK_SIP_* handlers and
 * Loki v3 EL3 hooks intact.
 */

typedef unsigned char      u8;
typedef unsigned short     u16;
typedef unsigned int       u32;
typedef unsigned long long u64;
typedef long long          s64;

#define SECURE		0U
#define NON_SECURE	1U

#define OPTEE_PSTATE_UNKNOWN	0U
#define OPTEE_PSTATE_OFF	1U
#define OPTEE_PSTATE_ON		2U
#define OPTEE_PSTATE_SUSPEND	3U

#define FUNCID_TYPE_SHIFT	31U
#define SMC_TYPE_FAST		1U

#define TEESMC_OPTEED_RETURN_ENTRY_DONE		0xBE000000U
#define TEESMC_OPTEED_RETURN_ON_DONE		0xBE000001U
#define TEESMC_OPTEED_RETURN_OFF_DONE		0xBE000002U
#define TEESMC_OPTEED_RETURN_SUSPEND_DONE	0xBE000003U
#define TEESMC_OPTEED_RETURN_RESUME_DONE	0xBE000004U
#define TEESMC_OPTEED_RETURN_CALL_DONE		0xBE000005U
#define TEESMC_OPTEED_RETURN_FIQ_DONE		0xBE000006U
#define TEESMC_OPTEED_RETURN_SYSTEM_OFF_DONE	0xBE000007U
#define TEESMC_OPTEED_RETURN_SYSTEM_RESET_DONE	0xBE000008U

#define PSCI_TOS_NOT_PRESENT_MP	2

#define INTR_TYPE_S_EL1		0U
#define INTR_RM_FROM_NS		2U

#define PARAM_EP		0x01U
#define VERSION_1		0x01U
#define EP_ST_ENABLE		0x04U
#define SPSR_EL1H_MASKED	0x3C5U

struct optee_vectors {
	u32 yield_smc_entry;
	u32 fast_smc_entry;
	u32 cpu_on_entry;
	u32 cpu_off_entry;
	u32 cpu_resume_entry;
	u32 cpu_suspend_entry;
	u32 fiq_entry;
	u32 system_off_entry;
	u32 system_reset_entry;
};

/* Matches MT6789 BL31 sizeof(cpu_context_t) == 0x1f0 */
struct cpu_context {
	u64 gpregs[32];		/* +0x000..+0x0ff: x0..x30, sp_el0 */
	u8  rest[0x1f0 - 256];	/* +0x100..+0x1ef: el3state + el1_sysregs */
};

/* Matches MT6789 BL31 stride 0x250 @ 0x4822f060 (8 cores) */
struct optee_context {
	u32 state;		/* +0x00 */
	u32 pad;		/* +0x04 */
	u64 mpidr;		/* +0x08 */
	u64 c_rt_ctx;		/* +0x10 */
	u64 pad2;		/* +0x18 */
	struct cpu_context cpu_ctx; /* +0x20 */
};

_Static_assert(sizeof(struct optee_context) == 0x210, "ctx header+cpu_ctx check");

struct param_header {
	u8 type;
	u8 version;
	u16 size;
	u32 attr;
};

struct aapcs64_params {
	u64 arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7;
};

struct entry_point_info {
	struct param_header h;
	u64 pc;
	u32 spsr;
	u32 pad;
	struct aapcs64_params args;
};

/* Verified MT6789 BL31 v2.4 (0x48200000) primitives */
#define BL31_PLAT_GET_NEXT_IMAGE_EP_INFO ((struct entry_point_info *(*)(u32))0x48204860ULL)
#define BL31_REGISTER_BL32_INIT          ((void (*)(int (*)(void)))0x48204a00ULL)
#define PSCI_REGISTER_SPD_PM_HOOK        ((void (*)(const void *))0x482132f0ULL)
#define REGISTER_INTR_HANDLER            ((int (*)(u32, u64 (*)(u32, u32, void *, void *), u64))0x482149f4ULL)
#define PLAT_MY_CORE_POS                 ((u32 (*)(void))0x48203e6cULL)
#define CM_SET_CONTEXT_BY_INDEX          ((void (*)(u64, void *, u32))0x48205b04ULL)
#define CM_INIT_MY_CONTEXT               ((void (*)(const struct entry_point_info *))0x482059e8ULL)
#define CM_GET_CONTEXT                   ((struct cpu_context *(*)(u32))0x48205988ULL)
#define CM_SET_NEXT_ERET_CONTEXT         ((void (*)(u32))0x48205b50ULL)
#define CM_EL1_SYSREGS_SAVE              ((void (*)(u32))0x482058f0ULL)
#define CM_EL1_SYSREGS_RESTORE           ((void (*)(u32))0x48205858ULL)
#define CM_SET_ELR_EL3                   ((void (*)(u32, u64))0x48205b2cULL)
#define BL31_ENTER_SP                    ((u64 (*)(u64 *))0x4820416cULL)
#define BL31_EXIT_SP                     ((void (*)(u64, u64))0x48204194ULL)
#define BL31_PANIC                       ((void (*)(void))0x482036dcULL)

/* Reuse static BL31 .bss slots (clear of Loki's state @ 0x48230800) */
#define OPTEE_VECTOR_TABLE_PTR  (*(struct optee_vectors * volatile *)0x482302e0ULL)
#define OPTEE_CTX_ARRAY_BASE    0x4822f060ULL
#define OPTEE_CTX_STRIDE        0x250ULL

/* Replaced in-place @ 0x48221078 by patch_bl31.py */
#define OPTEED_PM_ADDR          ((const void *)0x48221078ULL)

static inline struct optee_context *get_optee_ctx(void)
{
	u32 id = PLAT_MY_CORE_POS();
	return (struct optee_context *)(OPTEE_CTX_ARRAY_BASE + (u64)id * OPTEE_CTX_STRIDE);
}

static inline u64 read_mpidr_el1(void)
{
	u64 v;
	__asm__ volatile("mrs %0, mpidr_el1" : "=r"(v));
	return v;
}

static inline u64 read_elr_el3(void)
{
	u64 v;
	__asm__ volatile("mrs %0, elr_el3" : "=r"(v));
	return v;
}

static void init_ep(struct entry_point_info *ep, u64 pc)
{
	u64 *p = (u64 *)ep;
	for (unsigned i = 0; i < sizeof(*ep) / 8; i++)
		p[i] = 0;
	ep->h.type = PARAM_EP;
	ep->h.version = VERSION_1;
	ep->h.size = (u16)sizeof(*ep);
	ep->h.attr = SECURE | EP_ST_ENABLE;
	ep->pc = pc;
	ep->spsr = SPSR_EL1H_MASKED;
}

static void init_optee_ep_state(u64 pc, struct optee_context *ctx)
{
	struct entry_point_info ep;
	u32 core_pos = PLAT_MY_CORE_POS();

	ctx->mpidr = read_mpidr_el1();
	ctx->state = OPTEE_PSTATE_OFF;
	ctx->c_rt_ctx = 0;
	CM_SET_CONTEXT_BY_INDEX(core_pos, &ctx->cpu_ctx, SECURE);
	init_ep(&ep, pc);
	CM_INIT_MY_CONTEXT(&ep);
}

static u64 opteed_sync_sp_entry(struct optee_context *ctx)
{
	u64 rc;

	CM_EL1_SYSREGS_RESTORE(SECURE);
	CM_SET_NEXT_ERET_CONTEXT(SECURE);
	rc = BL31_ENTER_SP(&ctx->c_rt_ctx);
	ctx->c_rt_ctx = 0;
	return rc;
}

static void opteed_sync_sp_exit(struct optee_context *ctx, u64 ret)
{
	CM_EL1_SYSREGS_SAVE(SECURE);
	BL31_EXIT_SP(ctx->c_rt_ctx, ret);
}

void opteed_cpu_on_handler(u64 target_cpu)
{
	(void)target_cpu;
}

void opteed_cpu_on_finish_handler(u64 unused)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();
	u64 rc;

	(void)unused;
	if (!vt)
		return;
	init_optee_ep_state((u64)&vt->cpu_on_entry, ctx);
	rc = opteed_sync_sp_entry(ctx);
	if (rc != 0ULL)
		BL31_PANIC();
	ctx->state = OPTEE_PSTATE_ON;
}

int opteed_cpu_off_handler(u64 unused)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();
	u64 rc;

	(void)unused;
	if (!vt || ctx->state != OPTEE_PSTATE_ON)
		return 0;
	CM_SET_ELR_EL3(SECURE, (u64)&vt->cpu_off_entry);
	rc = opteed_sync_sp_entry(ctx);
	if (rc != 0ULL)
		BL31_PANIC();
	ctx->state = OPTEE_PSTATE_OFF;
	return 0;
}

void opteed_cpu_suspend_handler(u64 max_off_pwrlvl)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();
	u64 rc;

	if (!vt || ctx->state != OPTEE_PSTATE_ON)
		return;
	ctx->cpu_ctx.gpregs[0] = max_off_pwrlvl;
	CM_SET_ELR_EL3(SECURE, (u64)&vt->cpu_suspend_entry);
	rc = opteed_sync_sp_entry(ctx);
	if (rc != 0ULL)
		BL31_PANIC();
	ctx->state = OPTEE_PSTATE_SUSPEND;
}

void opteed_cpu_suspend_finish_handler(u64 max_off_pwrlvl, u64 abandon)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();
	u64 rc;

	(void)abandon;
	if (!vt || ctx->state != OPTEE_PSTATE_SUSPEND)
		return;
	ctx->cpu_ctx.gpregs[0] = max_off_pwrlvl;
	CM_SET_ELR_EL3(SECURE, (u64)&vt->cpu_resume_entry);
	rc = opteed_sync_sp_entry(ctx);
	if (rc != 0ULL)
		BL31_PANIC();
	ctx->state = OPTEE_PSTATE_ON;
}

int opteed_cpu_migrate_info(u64 *resident_cpu)
{
	(void)resident_cpu;
	return PSCI_TOS_NOT_PRESENT_MP;
}

void opteed_system_off(void)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();

	if (!vt)
		return;
	if (ctx->state == OPTEE_PSTATE_UNKNOWN)
		opteed_cpu_on_finish_handler(0);
	CM_SET_ELR_EL3(SECURE, (u64)&vt->system_off_entry);
	(void)opteed_sync_sp_entry(ctx);
}

void opteed_system_reset(void)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();

	if (!vt)
		return;
	if (ctx->state == OPTEE_PSTATE_UNKNOWN)
		opteed_cpu_on_finish_handler(0);
	CM_SET_ELR_EL3(SECURE, (u64)&vt->system_reset_entry);
	(void)opteed_sync_sp_entry(ctx);
}

u64 opteed_sel1_interrupt_handler(u32 id, u32 flags, void *handle, void *cookie)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();

	(void)id;
	(void)flags;
	(void)handle;
	(void)cookie;

	if (!vt)
		return 0;

	CM_EL1_SYSREGS_SAVE(NON_SECURE);
	if (ctx->state == OPTEE_PSTATE_UNKNOWN)
		opteed_cpu_on_finish_handler(0);

	CM_SET_ELR_EL3(SECURE, (u64)&vt->fiq_entry);
	CM_EL1_SYSREGS_RESTORE(SECURE);
	CM_SET_NEXT_ERET_CONTEXT(SECURE);
	ctx->cpu_ctx.gpregs[0] = read_elr_el3();
	return (u64)&ctx->cpu_ctx;
}

static int opteed_init(void)
{
	struct entry_point_info *ep = BL31_PLAT_GET_NEXT_IMAGE_EP_INFO(SECURE);
	struct optee_context *ctx = get_optee_ctx();
	u64 pc = (ep && ep->pc) ? ep->pc : 0x70000000ULL;
	u64 rc;

	init_optee_ep_state(pc, ctx);
	rc = opteed_sync_sp_entry(ctx);
	return rc != 0ULL ? 1 : 0;
}

int opteed_setup(void)
{
	struct entry_point_info *ep = BL31_PLAT_GET_NEXT_IMAGE_EP_INFO(SECURE);
	struct optee_context *ctx = get_optee_ctx();

	if (!ep || !ep->pc)
		return 1;
	OPTEE_VECTOR_TABLE_PTR = (struct optee_vectors *)0;
	init_optee_ep_state(ep->pc, ctx);
	BL31_REGISTER_BL32_INIT(opteed_init);
	return 0;
}

u64 opteed_smc_handler(u32 smc_fid, u64 x1, u64 x2, u64 x3, u64 x4,
		       void *cookie, void *handle, u64 flags)
{
	struct optee_vectors *vt = OPTEE_VECTOR_TABLE_PTR;
	struct optee_context *ctx = get_optee_ctx();
	struct cpu_context *ns_ctx;

	(void)cookie;

	if (flags & 1ULL) {
		ns_ctx = (struct cpu_context *)handle;
		CM_EL1_SYSREGS_SAVE(NON_SECURE);

		if (!vt) {
			ns_ctx->gpregs[0] = (u64)(s64)-1;
			return (u64)ns_ctx;
		}
		if (ctx->state == OPTEE_PSTATE_UNKNOWN)
			opteed_cpu_on_finish_handler(0);

		if ((smc_fid >> FUNCID_TYPE_SHIFT) & SMC_TYPE_FAST)
			CM_SET_ELR_EL3(SECURE, (u64)&vt->fast_smc_entry);
		else
			CM_SET_ELR_EL3(SECURE, (u64)&vt->yield_smc_entry);

		CM_EL1_SYSREGS_RESTORE(SECURE);
		CM_SET_NEXT_ERET_CONTEXT(SECURE);

		ctx->cpu_ctx.gpregs[0] = smc_fid;
		ctx->cpu_ctx.gpregs[1] = x1;
		ctx->cpu_ctx.gpregs[2] = x2;
		ctx->cpu_ctx.gpregs[3] = x3;
		ctx->cpu_ctx.gpregs[4] = ns_ctx->gpregs[4];
		ctx->cpu_ctx.gpregs[5] = ns_ctx->gpregs[5];
		ctx->cpu_ctx.gpregs[6] = ns_ctx->gpregs[6];
		ctx->cpu_ctx.gpregs[7] = ns_ctx->gpregs[7];
		return (u64)&ctx->cpu_ctx;
	}

	switch (smc_fid) {
	case TEESMC_OPTEED_RETURN_ENTRY_DONE:
		vt = (struct optee_vectors *)x1;
		OPTEE_VECTOR_TABLE_PTR = vt;
		if (vt) {
			ctx->state = OPTEE_PSTATE_ON;
			PSCI_REGISTER_SPD_PM_HOOK(OPTEED_PM_ADDR);
			if (REGISTER_INTR_HANDLER(INTR_TYPE_S_EL1,
						  opteed_sel1_interrupt_handler,
						  INTR_RM_FROM_NS) != 0)
				BL31_PANIC();
		}
		opteed_sync_sp_exit(ctx, x1);
		break;

	case TEESMC_OPTEED_RETURN_ON_DONE:
	case TEESMC_OPTEED_RETURN_OFF_DONE:
	case TEESMC_OPTEED_RETURN_SUSPEND_DONE:
	case TEESMC_OPTEED_RETURN_RESUME_DONE:
	case TEESMC_OPTEED_RETURN_SYSTEM_OFF_DONE:
	case TEESMC_OPTEED_RETURN_SYSTEM_RESET_DONE:
		opteed_sync_sp_exit(ctx, x1);
		break;

	case TEESMC_OPTEED_RETURN_CALL_DONE:
		CM_EL1_SYSREGS_SAVE(SECURE);
		ns_ctx = CM_GET_CONTEXT(NON_SECURE);
		CM_EL1_SYSREGS_RESTORE(NON_SECURE);
		CM_SET_NEXT_ERET_CONTEXT(NON_SECURE);
		ns_ctx->gpregs[0] = x1;
		ns_ctx->gpregs[1] = x2;
		ns_ctx->gpregs[2] = x3;
		ns_ctx->gpregs[3] = x4;
		return (u64)ns_ctx;

	case TEESMC_OPTEED_RETURN_FIQ_DONE:
		ns_ctx = CM_GET_CONTEXT(NON_SECURE);
		CM_EL1_SYSREGS_RESTORE(NON_SECURE);
		CM_SET_NEXT_ERET_CONTEXT(NON_SECURE);
		return (u64)ns_ctx;

	default:
		BL31_PANIC();
	}
	return 0;
}
