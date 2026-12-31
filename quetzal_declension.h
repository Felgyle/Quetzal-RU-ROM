#ifndef QUETZAL_DECLENSION_H
#define QUETZAL_DECLENSION_H

#include <stdint.h>

#ifndef QUETZAL_TYPES_DEFINED
#define QUETZAL_TYPES_DEFINED
typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int8_t   s8;
typedef int16_t  s16;
#endif

/* Shared binary wire-format constants for inline Russian declension & gender tags.
 * Consumed by quetzal_ext.c (runtime hooks) and tools/dte_codec.py / validate_translations.py.
 *
 * TAG_CASE_GEN  : 0xFC 0x19 (2-byte shorthand for GEN before 0xFD <pid> or plain phrase)
 * TAG_GENDER_MF : 0xFC 0x1A <ctx> <male_len> <female_len> <male_bytes...> <female_bytes...>
 * TAG_CASE_EXT  : 0xFC 0x1B <case_id> (0=GEN, 1=DAT, 2=ACC, 3=INS, 4=PRE)
 */
#define RU_TAG_PREFIX            0xFCu
#define RU_TAG_CASE_GEN          0x19u
#define RU_TAG_GENDER_MF         0x1Au
#define RU_TAG_CASE_EXT          0x1Bu

#define RU_CASE_GEN              0u
#define RU_CASE_DAT              1u
#define RU_CASE_ACC              2u
#define RU_CASE_INS              3u
#define RU_CASE_PRE              4u
#define RU_CASE_COUNT            5u

#define RU_GENDER_CTX_ATTACKER   0u  /* gBattleMons[gBattlerAttacker] */
#define RU_GENDER_CTX_TARGET     1u  /* gBattleMons[gBattlerTarget] */
#define RU_GENDER_CTX_EFFECT     2u  /* gBattleMons[gEffectBattler] */
#define RU_GENDER_CTX_SCRIPTING  3u  /* gBattleMons[gBattleScripting.battler] */
#define RU_GENDER_CTX_PLAYER     4u  /* gSaveBlock2Ptr->playerGender (0=M, 1=F) */
#define RU_GENDER_CTX_RIVAL      5u  /* opposite of playerGender */
#define RU_GENDER_CTX_ACTIVE     6u  /* active placeholder's battler/trainer context */
#define RU_GENDER_CTX_OPPONENT1  7u  /* GetBattlerAtPosition(B_POSITION_OPPONENT_LEFT = 1) */

#define RU_PRONOUN_MASC          0u  /* ♂ Он/его */
#define RU_PRONOUN_FEM           1u  /* ♀ Она/её */
#define RU_PRONOUN_PLUR          2u  /* ⚥ Они/их */
#define RU_PRONOUN_INDECL        3u  /* 🜬 Именное */

#define RU_DECL_MODE_DEFAULT     0u  /* standard Russian declension (general / ♂ / ⚥) */
#define RU_DECL_MODE_FEM         1u  /* feminine player: hard consonant & -й indeclinable; -а/-я 1st; -ь 3rd */
#define RU_DECL_MODE_INDECL      2u  /* 🜬 Именное: strictly unchanged in all cases */

typedef struct {
    const u8 *nom;
    const u8 *gen; /* NULL or gen_len == 0 => indeclinable */
    u8 nom_len;
    u8 gen_len;
} DeclException;

extern const DeclException kDeclExceptions[];
extern const u32 kDeclExceptionsCount;

/* Decline a plain 1-byte PCS3 phrase into Russian oblique case_id using decl_mode
 * (RU_DECL_MODE_DEFAULT=0, RU_DECL_MODE_FEM=1, RU_DECL_MODE_INDECL=2). */
u32 ru_decline_case_with_mode(
    const u8 *src, u32 src_len, u8 case_id, u8 decl_mode, u8 *dst, u32 dst_cap
);

/* Decline a plain 1-byte PCS3 phrase into Russian oblique case_id
 * (RU_CASE_GEN=0, DAT=1, ACC=2, INS=3, PRE=4). Invalid case_id copies unchanged.
 * Stops at src_len or the first 0xFF byte.
 * Precondition: dst must not alias or overlap src.
 * Writes at most (dst_cap - 1) bytes plus a 0xFF terminator when dst_cap > 0.
 * Returns the number of written bytes excluding the 0xFF terminator. */
u32 ru_decline_case(const u8 *src, u32 src_len, u8 case_id, u8 *dst, u32 dst_cap);

/* Shorthand for ru_decline_case(src, src_len, RU_CASE_GEN, dst, dst_cap). */
u32 ru_decline_gen(const u8 *src, u32 src_len, u8 *dst, u32 dst_cap);

/* Copy female branch iff is_female == 1, otherwise masculine fallback.
 * Stops at branch_len or the first 0xFF byte.
 * Precondition: dst must not alias or overlap male or female.
 * Writes at most (dst_cap - 1) bytes plus a 0xFF terminator when dst_cap > 0.
 * Returns the number of written bytes excluding the 0xFF terminator. */
u32 ru_select_gender_branch(
    const u8 *male, u32 male_len,
    const u8 *female, u32 female_len,
    u8 is_female,
    u8 *dst, u32 dst_cap
);

#endif /* QUETZAL_DECLENSION_H */
