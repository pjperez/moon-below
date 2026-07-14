CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -std=c99
TARGET = moon-below-native
SOURCES = main.c transformer.c fixedpoint.c multiply_table.c weight_reader.c \
          chunked_weight_reader.c model_weights.c model_storage.c vocab.c

.PHONY: all test clean

all: $(TARGET)

$(TARGET): $(SOURCES)
	$(CC) $(CFLAGS) -o $@ $(SOURCES)

test: $(TARGET)
	./$(TARGET) --selftest

clean:
	$(RM) $(TARGET) $(TARGET).exe
