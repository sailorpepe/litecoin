"""Checks Litecoin with its real programs: run.py PART [FOLDER WITH THE PROGRAMS]. Private test chains only, no connection to anywhere.
prepare         puts the folders of this computer into test/config.ini, and what the functional tests need on Windows
proofs          the unit test for the freeze, many times in a row
unit            every group of unit tests in a process of its own, so one that hangs or crashes doesn't hide the others
functional N/M  part N of M of the functional tests
repairs         four functional tests with small repairs (the files in the folder tests), and warnings count as failures again
old             the functional tests that need old versions, with the official Windows programs from download.litecoin.org
app             the tests of the app, and a normal start of the app with a wallet
apptests        the unit tests of the app: where do they crash with Qt's "minimal" platform, and do they pass with a real window?
freeze          six wallets in one Litecoin send MWEB payments at the same time. Does it stop answering?
fulldisk        a wallet gets a passphrase while its disk has only a few KB left. Are all private keys still there?
oldtype         the disk gets full while a wallet of the old type (Berkeley DB) makes new addresses. Is the wallet still fine after a stop, after unloading it, and is a backup complete?
busy            another program opens Litecoin's block file for a moment, again and again, like a virus scanner or a backup does. Are all old blocks still there?
arrive          ten blocks with an MWEB payment each arrive while the disk of the wallet is full. Does the wallet know them all later?"""
import base64, concurrent.futures as cf, http.client, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time
WIN, EXE = os.name == "nt", ".exe" if os.name == "nt" else ""
part, folder = sys.argv[1], os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else "src")
T0, PORT = time.time(), int(os.environ.get("PORT", 19500))
def say(*a): print(f"{time.time() - T0:7.1f}", *a, flush=True)

class Err(Exception): pass
class Node:
    def __init__(s, port, *args, exe="litecoind"): s.dir, s.port, s.args, s.p, s.exe = tempfile.mkdtemp(prefix="check-"), port, args, None, exe
    def start(s):
        s.p = subprocess.Popen([os.path.join(folder, s.exe + EXE), "-regtest", "-datadir=" + s.dir, f"-rpcport={s.port}", "-server", "-listen=0", "-connect=0", "-dns=0", "-dnsseed=0", "-discover=0", "-fallbackfee=0.0002", "-printtoconsole=0", *s.args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(600):
            time.sleep(.1)
            if s.p.poll() is not None: raise Err(f"Litecoin ended at the start: {s.p.returncode}")
            try: return s("getblockcount")
            except (Err, OSError): pass
        raise Err("Litecoin doesn't answer")
    def __call__(s, method, *params, w=None, t=120):
        try:
            with open(os.path.join(s.dir, "regtest", ".cookie"), "rb") as f: auth = base64.b64encode(f.read()).decode()
        except OSError: raise Err("it's closing or not there yet")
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
    # The tests need the module litecoin_scrypt, which has to be built with OpenSSL. Python can calculate the same hash.
    import sysconfig
    with open(os.path.join(os.environ.get("PURELIB", sysconfig.get_paths()["purelib"]), "litecoin_scrypt.py"), "w") as f: f.write("import hashlib\ndef getPoWHash(header): return hashlib.scrypt(header, salt=header, n=1024, r=1, p=1, dklen=32)\n")
    for name, old, new in (
            # It imports something it doesn't use and that Windows doesn't have.
            ("mweb_pegout_all.py", "from sys import setdlopenflags\n", ""),
            # The same folder, but once with / and once with \\.
            ("wallet_migration.py", 'assert_equal(os.path.dirname(info["backup_path"]), wallet_path)', 'assert_equal(os.path.normpath(os.path.dirname(info["backup_path"])), wallet_path)'),
            # Windows programs that were built on Linux handle symlinks differently. Bitcoin Core skips these checks on Windows too.
            ("wallet_multiwallet.py", "assert_debug_log(expected_msgs=['Error scanning'])", "assert_debug_log(expected_msgs=[])"),
            ("wallet_multiwallet.py", "        os.symlink('..', wallet_dir('recursive_dir_symlink'))\n", ""),
            ("wallet_multiwallet.py", "        os.mkdir(wallet_dir('self_walletdat_symlink'))\n        os.symlink('wallet.dat', wallet_dir('self_walletdat_symlink/wallet.dat'))\n", "")):
        file = os.path.join("test", "functional", name); x = open(file, encoding="utf8").read(); assert x.count(old) == 1, name
        with open(file, "w", encoding="utf8", newline="\n") as f: f.write(x.replace(old, new))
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

def proofs(times):
    exe = os.path.join(folder, "test", "test_litecoin" + EXE); hangs = 0
    for i in range(times):
        try: p = subprocess.run([exe, "--run_test=TestRangeProofs/RangeProofsInParallel", "--log_level=error"], capture_output=True, text=True, errors="replace", timeout=60); assert p.returncode == 0, p.stdout + p.stderr
        except subprocess.TimeoutExpired: hangs += 1; say("run", i + 1, "hangs")
    say(f"RESULT proofs: hangs in {hangs} of {times} runs"); return hangs

def functional(n, m):
    sys.path.insert(0, os.path.join("test", "functional")); import test_runner
    names = sorted({s.split()[0] for s in test_runner.BASE_SCRIPTS}); mine = names[n - 1::m]; say(f"{len(mine)} of {len(names)} test files")
    return subprocess.run([sys.executable, os.path.join("test", "functional", "test_runner.py"), "--jobs=4", "--timeout-factor=8", "--quiet", "--combinedlogslen=400", "--tmpdirprefix=" + tempfile.gettempdir(), *mine]).returncode

def repairs():
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests"); names = sorted(os.listdir(d)); env = {k: v for k, v in os.environ.items() if k != "PYTHONWARNINGS"}
    for f in names: shutil.copy(os.path.join(d, f), os.path.join("test", "functional", f))
    return subprocess.run([sys.executable, os.path.join("test", "functional", "test_runner.py"), "--jobs=4", "--timeout-factor=8", "--quiet", "--combinedlogslen=400", "--tmpdirprefix=" + tempfile.gettempdir(), *names], env=env).returncode

OLD = {"0.14.2": "c47b196a45f64dbfc9d13b66b50d4da82a263d95b36577e64b31c37590f718b2", "0.15.1": "eae66242ef66ee22f403ade0c2795ff74f6654bf3fc546e99bde2e6e4c9e148f", "0.16.3": "1958608b52056d0489451cdba4f631b3010419ea85edc9271a9efe4341870b4d", "0.17.1": "8060e9bface9bbdc22c74a2687b211c8b4e32fe03c0e6c537c12de0ff6f0813b",
       "0.18.1": "9ff1f552f8ed3f058a56332defa7c61cfb345848428d7b419182096eca2ac99a", "0.21.2.2": "df4e4a2d3de2c4990274e9a8cd51adfe95b748014a60188877d5342929e462f3", "0.21.5.8": "78593091ef3545a2f06335d5f9ac5137a59e258d17e978951db693083b294109"}
def old():
    import hashlib, zipfile
    top = os.path.abspath("releases")
    for v, h in OLD.items():
        name = f"litecoin-{v}-win64.zip"; subprocess.run(["curl", "-sSf", "--retry", "3", "--output", name, f"https://download.litecoin.org/litecoin-{v}/win/{name}"], check=True)  # with curl, like test/get_previous_releases.py
        with open(name, "rb") as f: assert hashlib.sha256(f.read()).hexdigest() == h, v
        b = os.path.join(top, "v" + v, "bin"); os.makedirs(b)
        with zipfile.ZipFile(name) as z:
            for n in z.namelist():
                f = n.split("/")[-1]
                if "/bin/" in n and f.endswith(".exe") and "test" not in f:
                    x = z.read(n)
                    for o in (f, f[:-4]):  # the tests leave out .exe
                        with open(os.path.join(b, o), "wb") as w: w.write(x)
        say(v, "has the official checksum:", subprocess.run([os.path.join(b, "litecoind.exe"), "-version"], capture_output=True, text=True).stdout.splitlines()[0])
    for name, a, b in (
            # Windows can't rename a file to a name that's already taken.
            ("mempool_compatibility.py", "os.rename(", "os.replace("),
            # Berkeley DB uses bigger pages on Windows.
            (os.path.join("test_framework", "bdb.py"), "PAGESIZE = 4096\n", "PAGESIZE = 8192\n"),
            # 0.17.1 keeps a file of the wallet open until it's stopped.
            ("feature_backwards_compatibility.py", '            shutil.rmtree(os.path.join(node_v17_wallets_dir, "u1_v17"))\n', '            self.stop_node(node_v17.index)\n            shutil.rmtree(os.path.join(node_v17_wallets_dir, "u1_v17"))\n            self.start_node(node_v17.index)\n'),
            # The same file, but once with / and once with \\.
            ("feature_backwards_compatibility.py", '.format(os.path.join(node_master_wallets_dir, "u1_v16"))', '.format(os.path.normpath(os.path.join(node_master_wallets_dir, "u1_v16")))')):
        f = os.path.join("test", "functional", name)
        with open(f, encoding="utf8") as x: t = x.read()
        if WIN or "normpath" in b:
            with open(f, "w", encoding="utf8", newline="\n") as x: x.write(t.replace(a, b))
    subprocess.run([sys.executable, os.path.join("test", "functional", "create_cache.py"), "--tmpdir=" + os.path.join(tempfile.gettempdir(), "cache"), "--portseed=49", "--timeout-factor=8"], check=True, capture_output=True)
    sys.path.insert(0, os.path.join("test", "functional")); import test_runner
    names = ("feature_unsupported_utxo_db.py", "mweb_wallet_upgrade.py", "mweb_node_compatibility.py", "feature_backwards_compatibility.py", "feature_txindex_compatibility.py", "mempool_compatibility.py", "wallet_inactive_hdchains.py", "wallet_upgradewallet.py"); todo = [x for x in test_runner.ALL_SCRIPTS if x.split()[0] in names]
    def one(i):  # not with test_runner.py, because its folder name has letters that the oldest versions can't handle on Windows
        x = todo[i].split(); d = os.path.join(tempfile.gettempdir(), f"old{i}"); p = subprocess.run([sys.executable, os.path.join("test", "functional", x[0]), *x[1:], "--tmpdir=" + d, f"--portseed={50 + i}", "--timeout-factor=8", "--nocleanup"], env={**os.environ, "PREVIOUS_RELEASES_DIR": top}, capture_output=True, text=True, errors="replace")
        r = {0: "passed", 77: "skipped"}.get(p.returncode, "FAILED"); say(f"{todo[i]}: {r}", "" if r == "passed" else "\n" + (p.stdout + p.stderr)[-6000:]); return r == "FAILED"
    with cf.ThreadPoolExecutor(3) as ex: bad = sum(ex.map(one, range(len(todo))))
    say(f"RESULT old: {bad} of {len(todo)} failed"); return bad

def app():
    bad = 0; t = os.path.join(folder, "qt", "test", "test_litecoin-qt" + EXE)
    if os.path.exists(t):
        p = subprocess.run([t], capture_output=True, text=True, errors="replace", timeout=1500); o = p.stdout + p.stderr; bad += p.returncode != 0
        say("tests of the app:", "passed" if p.returncode == 0 else f"FAILED ({p.returncode})"); print("\n".join(x for x in o.splitlines() if re.match(r"^(FAIL|XPASS|Totals|\\*+ Start)", x)), flush=True); p.returncode and print(o[-5000:])
    else: say("the tests of the app can't be built for Windows")
    n = Node(PORT, "-keypool=5", "-splash=0", "-choosedatadir=0", "-maxtxfee=10", exe=os.path.join("qt", "litecoin-qt"))
    try:
        n.start(); n("createwallet", "w"); m = n("getnewaddress"); n("generatetoaddress", 431, m); n("sendtoaddress", n("getnewaddress", "", "mweb"), 5); n("generatetoaddress", 2, m); n("encryptwallet", "pass"); time.sleep(5); a = n("getbalance")
        title = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {n.p.pid}).MainWindowTitle + ' | responding: ' + (Get-Process -Id {n.p.pid}).Responding"], capture_output=True, text=True).stdout.strip() if WIN else ""; e = n.stop(); say("the app:", title, "| balance", a, "| closed:", e)
        n.start(); n("loadwallet", "w") if "w" not in n("listwallets") else None; b = n("getbalance"); e = n.stop(); say("the app again: balance", b, "| closed:", e); bad += a != b or e != 0
    finally: n.p and n.stop(); shutil.rmtree(n.dir, ignore_errors=True)
    say("RESULT app:", "fine" if not bad else "PROBLEMS"); return bad

def apptests():
    import bisect, glob
    t = os.path.join(folder, "qt", "test", "test_litecoin-qt" + EXE); bad = 0
    def names(text):  # puts the names of the functions behind the addresses, like test_litecoin_qt+0x1234
        with open("names.txt", encoding="utf8", errors="replace") as f: rows = [(int(x.split(" ", 2)[0], 16), x.rstrip().split(" ", 2)[2]) for x in f]
        with open("base.txt") as f: base = int(f.read().split()[1], 16)
        at = [r[0] for r in rows]
        def name(m): i = bisect.bisect_right(at, base + int(m.group(1), 16)) - 1; return f"{m.group(0)} = {rows[i][1][:150]}"
        return re.sub(r"test_litecoin_qt\+0x([0-9a-f]+)", name, text.replace("`", ""))
    cdb = glob.glob(r"C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe"); say("debugger:", cdb)
    for platform in ("minimal", "windows"):
        # On Windows the results only go to a debugger. The commands after -c run where it crashes.
        d = tempfile.mkdtemp(prefix="apptests-"); env = {**os.environ, "QT_QPA_PLATFORM": platform}
        try: r = subprocess.run([t], capture_output=True, text=True, errors="replace", timeout=120, env=env).returncode
        except subprocess.TimeoutExpired: r = "still running after 120 s"
        say(f"platform {platform}: exit {r}"); bad += r != 0
        if cdb:
            try: o = subprocess.run([cdb[0], "-g", "-G", "-c", ".lastevent; r; kn 60; q", t], capture_output=True, text=True, errors="replace", timeout=240, env=env, stdin=subprocess.DEVNULL).stdout
            except subprocess.TimeoutExpired as e: o = (e.stdout or b"").decode("utf8", "replace") + "\n(still running after 240 s)"
            o = re.sub(r"^ModLoad:.*\n", "", names(o), flags=re.M); print(o[:3000] + ("\n[...]\n" + o[3000:][-14000:] if len(o) > 3000 else ""), flush=True)
    say("RESULT apptests: " + ("fine" if not bad else f"{bad} of 2 platforms with problems")); return bad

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

def small_disk(mb=int(os.environ.get("DISK_MB", 30))):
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
def empty(disk):
    for i in range(4):
        if os.path.exists(os.path.join(disk, f"filler{i}")): os.remove(os.path.join(disk, f"filler{i}"))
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
            empty(disk)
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

def oldtype(sizes, many=60):
    disk, clean = small_disk(); wallets = os.path.join(disk, "w"); os.mkdir(wallets); say(f"small disk: {shutil.disk_usage(disk).total // 1024} KB"); wrong = {}; n = Node(PORT, "-keypool=5", "-persistmempool=0", "-deprecatedrpc=create_bdb", "-walletdir=" + wallets); keep, other = os.path.join(n.dir, "keep"), os.path.join(n.dir, "backup.dat")
    def load():
        try: n("loadwallet", "r"); return "loads"
        except Err as e: return "loads" if "already loaded" in str(e) else f"DOESN'T LOAD: {str(e).replace(wallets, '')[:90]}"
    try:
        n.start(); n("createwallet", "r", False, False, "", False, False); assert n("getwalletinfo", w="r")["format"] == "bdb"; first = {a: n("dumpprivkey", a, w="r") for a in (n("getnewaddress", w="r") for _ in range(10))}; n.stop(); shutil.copytree(os.path.join(wallets, "r"), keep)
        for way in ("stop", "unload", "backup"):
            for kb in sizes:
                shutil.rmtree(os.path.join(wallets, "r")); shutil.copytree(keep, os.path.join(wallets, "r")); n.start(); load(); free, new, says = fill(disk, kb), [], ""
                for _ in range(many):
                    try: new.append(n("getnewaddress", w="r"))
                    except Err as e: says = f", then: {str(e)[:60]}"; break
                if way == "unload":
                    try: n("unloadwallet", "r")
                    except Err as e: says += f", unloadwallet: {str(e)[:60]}"
                    empty(disk)
                else:
                    if way == "backup":
                        try: n("backupwallet", other, w="r"); says += ", backupwallet says it worked"
                        except Err as e: says += f", backupwallet: {str(e)[:60]}"
                    x = n.stop(); says += "" if x == 0 else f", Litecoin ended: {x}"; empty(disk)
                    if way == "backup" and "says it worked" in says: shutil.rmtree(os.path.join(wallets, "r")); os.mkdir(os.path.join(wallets, "r")); shutil.copy(other, os.path.join(wallets, "r", "wallet.dat"))
                    n.start()
                opens = load(); right = there = 0
                if opens == "loads":
                    for a, k in first.items():
                        try: right += n("dumpprivkey", a, w="r") == k
                        except Err: pass
                    for a in new:
                        try: there += n("getaddressinfo", a, w="r")["ismine"]
                        except Err: pass
                n.stop(); os.path.exists(other) and os.remove(other); bad = opens != "loads" or right < 10 or there < len(new); wrong[way] = wrong.get(way, 0) + bad
                say(f"{way}, {free:3} KB free, {len(new)} new addresses{says} | {opens}, old private keys {right} of 10, new addresses {there} of {len(new)}{' <-- WRONG' if bad else ''}")
        say("RESULT oldtype: " + ", ".join(f"{w}: {b} of {len(sizes)} wrong" for w, b in wrong.items())); return sum(wrong.values())
    finally: n.p and n.stop(); shutil.rmtree(n.dir, ignore_errors=True); clean()

BUSY = """import ctypes, os, sys
p = sys.argv[1]
if os.name == 'nt':  # opens the file for reading and lets nobody else write to it in the meantime
    k = ctypes.WinDLL('kernel32'); k.CreateFileW.restype = ctypes.c_void_p; k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]; k.CloseHandle.argtypes = [ctypes.c_void_p]; none = ctypes.c_void_p(-1).value
    while True:
        h = k.CreateFileW(p, 0x80000000, 1, None, 3, 0x80, None)
        if h != none: k.CloseHandle(h)
while True: os.chmod(p, 0o400); os.chmod(p, 0o600)  # elsewhere nobody can lock a file like that, so it's read-only for a moment
"""
def busy(runs, blocks=40):
    top = tempfile.mkdtemp(prefix="busy-"); keep = os.path.join(top, "keep"); a = Node(PORT); lost = {}
    try:
        a.start(); a("createwallet", "w"); m = a("getnewaddress"); a("generatetoaddress", 431, m); a("sendtoaddress", a("getnewaddress", "", "mweb"), 5); a("generatetoaddress", 9, m); tip = a("getblockcount"); a.stop(); shutil.copytree(a.dir, keep)
        for name in ("blk00000.dat", "rev00000.dat"):
            for i in range(runs):
                shutil.rmtree(a.dir); shutil.copytree(keep, a.dir); file = os.path.join(a.dir, "regtest", "blocks", name); a.start(); mined = 0
                try: a("loadwallet", "w")
                except Err: pass
                q = subprocess.Popen([sys.executable, "-c", BUSY, file])
                try:
                    for _ in range(blocks): a("generatetoaddress", 1, m, t=20); mined += 1
                    says = "goes on"
                except Err as e: says = f"stops: {str(e)[:60]}"
                finally: q.kill(); q.wait(); WIN or os.chmod(file, 0o600)
                a.stop()
                with open(file, "rb") as f: empty = not any(f.read(1000))
                try: a.start(); gone = 0; starts = "starts again"
                except Err as e: gone, starts = tip, "DOESN'T START"
                if starts == "starts again":
                    for h in range(1, tip + 1):
                        try: a("getblock", a("getblockhash", h), 3)
                        except Err: gone += 1
                    a.stop()
                bad = bool(gone) or empty; lost[name] = lost.get(name, 0) + bad; say(f"{name}: after {mined} blocks {says} | {'the old data in the file is gone' if empty else 'the old data is there'}, {starts}, {gone} of the {tip} old blocks can't be read{' <-- LOST' if bad else ''}")
        say("RESULT busy: " + ", ".join(f"{k}: old data lost in {v} of {runs} runs" for k, v in lost.items())); return sum(lost.values())
    finally: a.p and a.stop(); shutil.rmtree(a.dir, ignore_errors=True); shutil.rmtree(top, ignore_errors=True)

# A program that reads the whole file like a backup or a checksum tool, closes it and waits. argv: file, pause in ms, file to count in
READER = r"""
import ctypes, os, sys, time
p, pause, count = sys.argv[1], int(sys.argv[2]) / 1000, sys.argv[3]; n = 0
if os.name == "nt":
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True); k.CreateFileW.restype = w.HANDLE; k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]; k.CloseHandle.argtypes = [w.HANDLE]
    k.ReadFile.argtypes = [w.HANDLE, w.LPVOID, w.DWORD, w.LPVOID, w.LPVOID]; none = w.HANDLE(-1).value; buf = ctypes.create_string_buffer(1 << 20); got = w.DWORD()
    while True:
        h = k.CreateFileW(p, 0x80000000, 1, None, 3, 0x80, None)  # GENERIC_READ, FILE_SHARE_READ: what .NET's File.OpenRead does
        if h != none:
            while k.ReadFile(h, buf, 1 << 20, ctypes.byref(got), None) and got.value: pass
            k.CloseHandle(h); n += 1
            with open(count, "w") as f: f.write(str(n))
        time.sleep(pause)
while True:
    os.chmod(p, 0o400); open(p, "rb").read(); os.chmod(p, 0o600); n += 1
    with open(count, "w") as f: f.write(str(n))
    time.sleep(pause)
"""
def reader(pauses, runs, blocks=150):
    top = tempfile.mkdtemp(prefix="reader-"); keep = os.path.join(top, "keep"); a = Node(PORT); out = {}
    try:
        a.start(); a("createwallet", "w"); m = a("getnewaddress"); a("generatetoaddress", 431, m); a("sendtoaddress", a("getnewaddress", "", "mweb"), 5); a("generatetoaddress", 9, m); a.stop(); shutil.copytree(a.dir, keep)
        for pause in pauses:
            r = out[pause] = {"emptied": 0, "stopped, nothing lost": 0, "nothing happened": 0, "reads": 0, "blocks": 0}
            for i in range(runs):
                shutil.rmtree(a.dir); shutil.copytree(keep, a.dir); file = os.path.join(a.dir, "regtest", "blocks", "blk00000.dat"); count = os.path.join(top, "count"); a.start()
                q = subprocess.Popen([sys.executable, "-c", READER, file, str(pause), count]); mined = 0; stopped = False
                try:
                    for _ in range(blocks): a("generatetoaddress", 1, m, t=20); mined += 1
                except Err: stopped = True
                finally: q.kill(); q.wait(); WIN or os.chmod(file, 0o600)
                a.stop()
                with open(file, "rb") as f: empty = not any(f.read(1000))
                try: n = int(open(count).read() or 0)
                except (OSError, ValueError): n = 0
                r["reads"] += n; r["blocks"] += mined; r["emptied" if empty else "stopped, nothing lost" if stopped else "nothing happened"] += 1; os.path.exists(count) and os.remove(count)
            say(f"pause {pause} ms: {r}")
        say("RESULT reader: " + " | ".join(f"{k} ms: emptied in {v['emptied']}, stopped in {v['stopped, nothing lost']}, nothing in {v['nothing happened']} of {runs} runs" for k, v in out.items())); return 0
    finally: a.p and a.stop(); shutil.rmtree(a.dir, ignore_errors=True); shutil.rmtree(top, ignore_errors=True)

def arrive(numbers):
    disk, clean = small_disk(); b = Node(PORT + 1, "-listen=1", "-listenonion=0", f"-bind=127.0.0.1:{PORT + 2}"); a = None; wrong = 0
    def same():
        try: a("addnode", f"127.0.0.1:{PORT + 2}", "onetry")
        except Err: pass
        for _ in range(300):
            if a.p.poll() is not None: return False
            try:
                if a("getblockcount") == b("getblockcount"): a("syncwithvalidationinterfacequeue"); time.sleep(.5); return a.p.poll() is None
            except (Err, OSError): pass
            time.sleep(.1)
        raise Err("not the same blocks")
    try:
        b.start(); b("createwallet", "w"); m = b("getnewaddress"); b("generatetoaddress", 431, m); b("sendtoaddress", b("getnewaddress", "", "mweb"), 300); b("generatetoaddress", 2, m); say(f"small disk: {shutil.disk_usage(disk).total // 1024} KB")
        for before in numbers:
            wallets = os.path.join(disk, f"w{before}"); os.mkdir(wallets); a = Node(PORT, "-keypool=5", "-walletdir=" + wallets); a.start(); a("createwallet", "r"); same(); x = a("getnewaddress", "", "mweb")
            for _ in range(before): b("sendtoaddress", x, 0.3); b("generatetoaddress", 1, m)
            same(); x = a("getnewaddress", "", "mweb"); a("setnetworkactive", False); time.sleep(.5)
            for _ in range(10): b("sendtoaddress", x, 0.1); b("generatetoaddress", 1, m)
            free = fill(disk, 0); a("setnetworkactive", True); ran = same(); empty(disk); b("generatetoaddress", 1, m); ran = ran and same(); a.stop()
            a.start(); a("loadwallet", "r"); same(); k = a("getbalance", w="r"); a("rescanblockchain", w="r"); z = a("getbalance", w="r"); a.stop(); shutil.rmtree(wallets); shutil.rmtree(a.dir, ignore_errors=True); ok = k == z == round(before * .3 + 1, 8); wrong += not ok
            say(f"{before:3} payments before, {free} KB free | {'kept running' if ran else 'stopped'} | after a new start: {k}, after a rescan: {z} | {'fine' if ok else 'WRONG'}")
        say(f"RESULT arrive: {wrong} of {len(numbers)} wallets are missing payments"); return wrong
    finally:
        for n in (a, b): n and n.p and n.stop(); n and shutil.rmtree(n.dir, ignore_errors=True)
        clean()

if part == "prepare": sys.exit(prepare())
if part == "unit": sys.exit(bool(unit()))
if part.startswith("functional"): sys.exit(functional(*map(int, part.split()[1].split("/"))))
if part.startswith("freeze"): r = [freeze() for _ in range(int(os.environ.get("TIMES", 6)))]; say(f"RESULT freeze: frozen in {sum(r)} of {len(r)} runs"); sys.exit(any(r))
if part == "fulldisk": sys.exit(bool(fulldisk([int(x) for x in os.environ.get("SIZES", "0 1 2 3 4 5 6 7 8 9 10 11 12 14 16 24 64 " * 3).split()])))
if part == "arrive": sys.exit(bool(arrive([int(x) for x in os.environ.get("NUMBERS", "1 3 5 7 8 9 10 11 12 13 14 15 16 18 20 22").split()])))
if part.startswith("reader"): sys.exit(reader([int(x) for x in part.split()[1:]], int(os.environ.get("TIMES", 20))))
if part == "busy": sys.exit(bool(busy(int(os.environ.get("TIMES", 12)))))
if part == "oldtype": sys.exit(bool(oldtype([int(x) for x in os.environ.get("SIZES", "0 4 8 16 32 64 128 256 0 4 8 16").split()])))
if part == "proofs": sys.exit(bool(proofs(int(os.environ.get("TIMES", 200)))))
if part in ("repairs", "old", "app", "apptests"): sys.exit(bool(globals()[part]()))
