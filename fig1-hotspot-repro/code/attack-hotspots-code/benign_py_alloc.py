import time

end = time.time() + 30
keep = []
while time.time() < end:
    for i in range(2000):
        keep.append([i] * 8)
    for i in range(0, len(keep), 2):
        keep[i] = None
    keep = [v for v in keep if v is not None]
    d = {i: str(i) for i in range(1000)}
    s = "".join("x" * 64 for _ in range(200))
