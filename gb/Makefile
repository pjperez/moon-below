PYTHON ?= python3

.PHONY: all clean

all:
	cd .. && $(PYTHON) tools/build_rom.py

clean:
	$(RM) moon-below.gb moon-below.map moon-below.noi moon-below.sym *.o
