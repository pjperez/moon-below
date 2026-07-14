#ifndef MULTIPLY_TABLE_H
#define MULTIPLY_TABLE_H
#include <stdint.h>
int32_t macmul_quarter(int8_t weight, int16_t activation);
int32_t macmul_lr35902(int8_t weight, int16_t activation);
int32_t macmul_lr35902_quarter(int8_t weight, int16_t activation);
int32_t macmul_u8_i16_lr35902_quarter(uint8_t weight, int16_t activation);
#ifdef __SDCC
int32_t dot24_lr35902(const int8_t *weights, const int16_t *values,
                      const uint8_t *bias) __sdcccall(0);
int32_t dot32_lr35902(const int8_t *weights, const int16_t *values,
                      const uint8_t *bias) __sdcccall(0);
int32_t dot24_i16_lr35902(const int16_t *left, const int16_t *right) __sdcccall(0);
#else
int32_t dot24_lr35902(const int8_t *weights, const int16_t *values, const uint8_t *bias);
int32_t dot32_lr35902(const int8_t *weights, const int16_t *values, const uint8_t *bias);
int32_t dot24_i16_lr35902(const int16_t *left, const int16_t *right);
#endif
#endif
