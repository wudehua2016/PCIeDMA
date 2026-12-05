x = 12345
while True:
    x = (x * 1103515245 + 12345) & 0xFFFFFFFF
    x ^= x >> 13
