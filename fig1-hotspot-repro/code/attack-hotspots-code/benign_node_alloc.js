let keep = [];
for (;;) {
  for (let i = 0; i < 10000; i++) keep.push({ a: i, b: 'x'.repeat(64) });
  if (keep.length > 200000) keep = [];
}
