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

typedef struct {
    const u8 *nom;
    const u8 *gen; /* NULL or gen_len == 0 => indeclinable */
    u8 nom_len;
    u8 gen_len;
} DeclException;

extern const DeclException kDeclExceptions[];
extern const u32 kDeclExceptionsCount;

/* Decline a plain 1-byte PCS3 phrase into Russian Genitive (GEN).
 * Stops at src_len or the first 0xFF byte.
 * Precondition: dst must not alias or overlap src.
 * Writes at most (dst_cap - 1) bytes plus a 0xFF terminator when dst_cap > 0.
 * Returns the number of written bytes excluding the 0xFF terminator. */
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
