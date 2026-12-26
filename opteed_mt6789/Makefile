# SPDX-License-Identifier: GPL-3.0-or-later
CROSS_COMPILE ?= aarch64-linux-gnu-
CC ?= $(CROSS_COMPILE)gcc
LD ?= $(CROSS_COMPILE)ld
OBJCOPY ?= $(CROSS_COMPILE)objcopy

CFLAGS := -Wall -Wextra -Werror -Os -ffreestanding -nostdlib -fno-common \
          -mstrict-align -mno-outline-atomics -fno-stack-protector -fPIE

all: opteed_mt6789.bin

opteed_mt6789.o: opteed_mt6789.c
	$(CC) $(CFLAGS) -c $< -o $@

opteed_mt6789.elf: opteed_mt6789.o opteed_mt6789.ld
	$(LD) -T opteed_mt6789.ld -nostdlib $< -o $@

opteed_mt6789.bin: opteed_mt6789.elf
	$(OBJCOPY) -O binary $< $@

clean:
	rm -f opteed_mt6789.o opteed_mt6789.elf opteed_mt6789.bin
