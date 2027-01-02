"""Checks Litecoin with its real programs: run.py PART [FOLDER WITH THE PROGRAMS]. Private test chains only, no connection to anywhere.
prepare         test/config.ini comes from the Linux computer that built the programs, so put in the folders of this one
unit            every group of unit tests in a process of its own, so one that hangs or crashes doesn't hide the others
functional N/M  part N of M of the functional tests
freeze          six wallets in one Litecoin send MWEB payments at the same time. Does it stop answering?
fulldisk        a wallet gets a passphrase while its disk has only a few KB left. Are all private keys still there?"""
import base64, concurrent.futures as cf, http.client, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time
WIN, EXE = os.name == "nt", ".exe" if os.name == "nt" else ""
part, folder = sys.argv[1], os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else "src")
T0, PORT = time.time(), int(os.environ.get("PORT", 19500))
def say(*a): print(f"{time.time() - T0:7.1f}", *a, flush=True)

class Err(Exception): pass
class Node:
    def __init__(s, port, *args): s.dir, s.port, s.args, s.p = tempfile.mkdtemp(prefix="check-"), port, args, None
    def start(s):
        s.p = subprocess.Popen([os.path.join(folder, "litecoind" + EXE), "-regtest", "-datadir=" + s.dir, f"-rpcport={s.port}", "-server", "-listen=0", "-connect=0", "-dns=0", "-dnsseed=0", "-discover=0", "-fallbackfee=0.0002", "-printtoconsole=0", *s.args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(600):
            time.sleep(.1)
            if s.p.poll() is not None: raise Err(f"Litecoin ended at the start: {s.p.returncode}")
            try: return s("getblockcount")
            except (Err, OSError): pass
        raise Err("Litecoin doesn't answer")
    def __call__(s, method, *params, w=None, t=120):
        with open(os.path.join(s.dir, "regtest", ".cookie"), "rb") as f: auth = base64.b64encode(f.read()).decode()
        c = http.client.HTTPConnection("127.0.0.1", s.port, timeout=t)
        try:
            c.request("POST", f"/wallet/{w}" if w else "/", json.dumps({"method": method, "params": params[0] if len(params) == 1 and isinstance(params[0], dict) else list(params), "id": 1}), {"Authorization": "Basic " + auth, "Content-Type": "application/json"})
            r = json.loads(c.getresponse().read() or "{}")
        except (OSError, http.client.HTTPException, ValueError) as e: raise Err(f"no answer ({type(e).__name__})")
        finally: c.close()
        if r.get("error"): raise Err(r["error"]["message"])
        return r.get("result")
    def stop(s):
        if s.p.poll() is None:
            try: s("stop")
            except Err: pass
            try: s.p.wait(60)
            except subprocess.TimeoutExpired: s.p.kill(); s.p.wait(); return "had to be killed"
        return s.p.returncode

def prepare():
    ini, here = os.path.join("test", "config.ini"), os.getcwd(); new = {"SRCDIR=": here, "BUILDDIR=": here, "RPCAUTH=": os.path.join(here, "share", "rpcauth", "rpcauth.py")}
    with open(ini, encoding="utf8") as f: lines = f.read().splitlines()
    with open(ini, "w", encoding="utf8") as f: f.write("\n".join(next((k + v for k, v in new.items() if x.startswith(k)), x) for x in lines) + "\n")
    print(open(ini, encoding="utf8").read()); print(subprocess.run([os.path.join(folder, "litecoind" + EXE), "-version"], capture_output=True, text=True).stdout.splitlines()[0], "|", sys.version, "|", sys.platform)

def unit():
    exe = os.path.join(folder, "test", "test_litecoin" + EXE); o = subprocess.run([exe, "--list_content"], capture_output=True, text=True)
    groups = [m.group(1) for m in re.finditer(r"^(\S+?)\*?$", o.stderr + o.stdout, re.M)]; say(len(groups), "groups"); assert len(groups) > 100
    def one(g):
        try: p = subprocess.run([exe, f"--run_test={g}", "--log_level=error", "--catch_system_errors=no"], capture_output=True, text=True, errors="replace", timeout=600)
        except subprocess.TimeoutExpired: return g, "HANGS", ""
        return g, "ok" if p.returncode == 0 else f"FAILED ({p.returncode})", (p.stdout + p.stderr)[-2500:]
    with cf.ThreadPoolExecutor(4) as ex: bad = [r for r in ex.map(one, groups) if r[1] != "ok"]
    for g, r, t in bad: say(f"{g}: {r}\n{t}\n")
    say(f"RESULT unit: {len(groups) - len(bad)} groups passed, {len(bad)} not: {', '.join(r[0] for r in bad)}"); return bad

def functional(n, m):
    sys.path.insert(0, os.path.join("test", "functional")); import test_runner
    names = sorted({s.split()[0] for s in test_runner.BASE_SCRIPTS}); mine = names[n - 1::m]; say(f"{len(mine)} of {len(names)} test files")
    return subprocess.run([sys.executable, os.path.join("test", "functional", "test_runner.py"), "--jobs=4", "--timeout-factor=8", "--quiet", "--combinedlogslen=400", "--tmpdirprefix=" + tempfile.gettempdir(), *mine]).returncode

def freeze(secs=60, k=6):
    n = Node(PORT, "-keypool=12", "-maxtxfee=10", "-rpcthreads=14", "-rpcworkqueue=200"); ws = [f"w{i}" for i in range(k)]; end, last, paid, errors = threading.Event(), {}, {}, {}
    try:
        n.start(); [n("createwallet", w) for w in ["m", *ws]]; m = n("getnewaddress", w="m"); n("generatetoaddress", 431, m)
        for w in ws: n("sendtoaddress", n("getnewaddress", "", "mweb", w=w), 60, w="m")
        n("generatetoaddress", 2, m)
        for r in range(4):
            for w in ws:
                for _ in range(2 ** r):
                    try: n("sendtoaddress", n("getnewaddress", "", "mweb", w=w), round(30 / 2 ** r, 3), w=w)
                    except Err: pass
            n("generatetoaddress", 1, m)
        to = [n("getnewaddress", "", "mweb", w=ws[(i + 1) % k]) for i in range(k)]; start = time.time()
        def pay(w, a):
            while not end.is_set():
                try: n("sendtoaddress", a, 0.01, w=w, t=3000); paid[w] = paid.get(w, 0) + 1
                except Err as e: errors[str(e)[:60]] = errors.get(str(e)[:60], 0) + 1; time.sleep(.2)
                last[w] = time.time()
        for w, a in zip(ws, to): last[w] = start; threading.Thread(target=pay, args=(w, a), daemon=True).start()
        mined = start
        while time.time() - start < secs:
            time.sleep(1); quiet = time.time() - max(last.values())
            if quiet > 20: break
            if time.time() - mined > 6 and quiet < 2:
                mined = time.time()
                try: n("generatetoaddress", 1, m, t=15)
                except Err: pass
        else:
            end.set(); say(f"not frozen: {sum(paid.values())} payments in {secs} s", errors or ""); return False
        answers = {}
        for name, call, w in (("getblockcount", ("getblockcount",), None), ("balance of a wallet that paid", ("getbalance",), ws[0]), ("list of wallets", ("listwallets",), None)):
            try: n(*call, w=w, t=5); answers[name] = "answers"
            except Err as e: answers[name] = str(e)
        say(f"FROZEN after {max(last.values()) - start:.0f} s and {sum(paid.values())} payments", answers)
        try: n("stop", t=5)
        except Err: pass
        try: n.p.wait(15); say("it ended after stop")
        except subprocess.TimeoutExpired: say("15 s after stop it's still there"); n.p.kill(); n.p.wait()
        end.set(); time.sleep(1); n.start(); same = 0
        for w in ws:
            try: n("loadwallet", w)
            except Err: pass
            a = n("getbalances", w=w)["mine"]; n("rescanblockchain", w=w); same += a == n("getbalances", w=w)["mine"]
        say(f"started again: {same} of {k} wallets have the same balance after a full rescan"); return True
    finally: end.set(); n.p and n.stop(); shutil.rmtree(n.dir, ignore_errors=True)

def small_disk(mb=30):
    d = tempfile.mkdtemp(prefix="disk-")
    if WIN:
        v, s = os.path.join(d, "small.vhd"), os.path.join(d, "script.txt"); assert not os.path.exists("S:\\")
        with open(s, "w") as f: f.write(f'create vdisk file="{v}" maximum={mb} type=fixed\nselect vdisk file="{v}"\nattach vdisk\ncreate partition primary\nformat fs=ntfs quick label=small\nassign letter=S\n')
        o = subprocess.run(["diskpart", "/s", s], capture_output=True, text=True); assert os.path.exists("S:\\"), o.stdout; return "S:\\", lambda: None
    if sys.platform == "darwin":
        v, p = os.path.join(d, "small.dmg"), os.path.join(d, "small"); os.mkdir(p); subprocess.run(["hdiutil", "create", "-quiet", "-size", f"{mb}m", "-fs", "HFS+", "-volname", "small", v], check=True); subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", p, v], check=True)
        return p, lambda: (subprocess.run(["hdiutil", "detach", "-quiet", "-force", p]), shutil.rmtree(d, ignore_errors=True))
    sys.exit("only for Windows and macOS")
def fill(disk, kb):
    for i, size in enumerate((1 << 20, 4096, 4096, 512)):
        try:
            with open(os.path.join(disk, f"filler{i}"), "ab", buffering=0) as f:
                while f.write(b"\xa5" * size): pass
        except OSError: pass
        time.sleep(.2)
    big = os.path.join(disk, "filler0")
    if kb: os.truncate(big, max(0, os.path.getsize(big) - kb * 1024))
    for _ in range(50):
        if shutil.disk_usage(disk).free >= kb * 1024: break
        time.sleep(.2)
    return shutil.disk_usage(disk).free // 1024
def keys(file):
    d = sqlite3.connect(f"file:{file.replace(os.sep, '/')}?mode=ro", uri=True)
    try: rows = [bytes(x[0]) for x in d.execute("select key from main")]
    finally: d.close()
    a, b, m = (sum(r[1:1 + r[0]] == name for r in rows) for name in (b"walletdescriptorkey", b"walletdescriptorckey", b"mkey")); return a, b, m
def fulldisk(sizes):
    disk, clean = small_disk(); wallets = os.path.join(disk, "w"); os.mkdir(wallets); say(f"small disk: {shutil.disk_usage(disk).total // 1024} KB"); file = os.path.join(wallets, "r", "wallet.dat"); lost = 0
    n = Node(PORT, "-keypool=5", "-persistmempool=0", "-walletdir=" + wallets); keep = os.path.join(n.dir, "keep")
    try:
        n.start(); [n("createwallet", w) for w in ("r", "x")]; n("generatetoaddress", 1, n("getnewaddress", w="r")); out = n("getnewaddress", w="x"); n("generatetoaddress", 101, out); say("balance", n("getbalance", w="r")); n.stop(); shutil.rmtree(os.path.join(wallets, "x")); shutil.copytree(os.path.join(wallets, "r"), keep); say("private keys before:", keys(file)[0])
        for kb in sizes:
            shutil.rmtree(os.path.join(wallets, "r")); shutil.copytree(keep, os.path.join(wallets, "r")); n.start()
            try: n("loadwallet", "r")
            except Err: pass
            free = fill(disk, kb)
            try: says = "it worked" if n("encryptwallet", "new", w="r") else "?"
            except Err as e: says = str(e)[:70]
            time.sleep(.3); dead = n.p.poll(); n.stop()
            for i in range(4):
                if os.path.exists(os.path.join(disk, f"filler{i}")): os.remove(os.path.join(disk, f"filler{i}"))
            try: a, b, m = keys(file); gone = b if b and not m else 0; inside = f"{a} readable keys, {b} encrypted keys, {m} master key"
            except sqlite3.Error as e: gone, inside = 0, f"can't be read: {e}"
            n.start(); opens = "opens"
            try: n("loadwallet", "r")
            except Err as e: opens = "already open" if "already loaded" in str(e) else f"DOESN'T OPEN: {str(e)[:90]}"
            try: n("walletpassphrase", "new", 60, w="r"); opens += ", the passphrase works"
            except Err as e: opens += ", no passphrase" if "unencrypted" in str(e) else f", passphrase: {str(e)[:60]}"
            try: spend = "can spend everything" if n("sendall", {"recipients": [out], "options": {"add_to_wallet": False}}, w="r").get("complete") else "CAN'T SIGN EVERYTHING"
            except Err as e: spend = f"can't spend: {str(e)[:60]}"
            n.stop(); bad = bool(gone) or "DOESN'T" in opens or "can spend" not in spend; lost += bad
            say(f"{free:5} KB free | encryptwallet: {says}{'' if dead is None else f' (Litecoin ended: {dead})'} | {inside}{f' <-- {gone} KEYS LOST' if gone else ''} | {opens}, {spend}")
        say(f"RESULT fulldisk: {lost} of {len(sizes)} wallets lost keys or can't be used anymore"); return lost
    finally: n.p and n.stop(); shutil.rmtree(n.dir, ignore_errors=True); clean()

if part == "prepare": sys.exit(prepare())
if part == "unit": sys.exit(bool(unit()))
if part.startswith("functional"): sys.exit(functional(*map(int, part.split()[1].split("/"))))
if part == "freeze": r = [freeze() for _ in range(int(os.environ.get("TIMES", 6)))]; say(f"RESULT freeze: frozen in {sum(r)} of {len(r)} runs"); sys.exit(any(r))
if part == "fulldisk": sys.exit(bool(fulldisk([int(x) for x in os.environ.get("SIZES", "0 0 0 4 4 8 8 12 16 16 24 32 48 64 96 128 256").split()])))
