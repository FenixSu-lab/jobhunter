import io

p = "jobhunter/cli.py"
s = io.open(p, encoding="utf-8").read()

old1 = """            jobs = await _prepare(a, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max)"""
new1 = """            jobs = await _prepare(a, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max,
                                  only=_only_list(args))"""
assert s.count(old1) == 2, s.count(old1)
s = s.replace(old1, new1)

old2 = """            jobs = await _prepare(adapter, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max)"""
new2 = """            jobs = await _prepare(adapter, _keywords(args.keyword), args.city,
                                  args.detail, args.detail_max,
                                  only=_only_list(args))"""
assert s.count(old2) == 1
s = s.replace(old2, new2)

io.open(p, "w", encoding="utf-8").write(s)
print("patched call sites")
