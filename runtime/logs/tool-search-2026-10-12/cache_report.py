"""Prompt-cache report per turn from request logs (Anthropic message_start usage), with the acceptance
condition of outcome 4: cache_read_N >= cache_read_{N-1} + cache_creation_{N-1}.
Usage: cache_report.py <logs-dir> <salt>...   Prints a table; exit 0 only if every turn after T1 meets it."""
import glob, json, sys

logs_dir, salts, bad = sys.argv[1], sys.argv[2:], 0
print("salt | turn | account | input | cache_read | cache_creation | condition")
for salt in salts:
    files = sorted(f for f in glob.glob(f"{logs_dir}/v1-responses-*.log") if f"[run {salt}" in open(f).read())
    if len(files) < 3:
        print(f"{salt} | too few turns ({len(files)})")
        bad = 1
        continue
    prev, accounts = None, set()
    for n, f in enumerate(files, 1):
        text = open(f).read()
        account = next((l.split("label=")[1].split(",")[0] for l in text.splitlines() if l.startswith("Auth:")), "?")
        usage = None
        for line in text[text.index("=== API RESPONSE 1 ==="):].splitlines():
            if line.startswith("data: ") and '"message_start"' in line:
                usage = json.loads(line[6:])["message"]["usage"]
                break
        accounts.add(account)
        if not usage or "cache_read_input_tokens" not in usage or "cache_creation_input_tokens" not in usage:
            print(f"{salt} | T{n} | {account} | missing usage")
            bad = 1
            break
        read, created = usage.get("cache_read_input_tokens", 0), usage.get("cache_creation_input_tokens", 0)
        cond = "-"
        if prev:
            ok = read >= prev[0] + prev[1]
            cond = "OK" if ok else f"MISS (need >= {prev[0] + prev[1]})"
            bad |= not ok
        print(f"{salt} | T{n} | {account} | {usage.get('input_tokens')} | {read} | {created} | {cond}")
        prev = (read, created)
    if len(accounts) != 1:
        print(f"{salt} | account changed {sorted(accounts)}")
        bad = 1
print(f"CACHE_EXIT={bad}")
sys.exit(bad)
