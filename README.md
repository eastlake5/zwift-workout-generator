# Zwift Workout Generator (ZWG)

A self-hosted generator of original Zwift `.zwo` bike workouts. Its rules come
from a measured analysis of the official Zwift workout collection (durations,
interval shapes, warmups, cadence drills, coaching text and so on), and every
workout it keeps is checked by a built-in classifier, so it really is the
type it was planned to be.

> ⚠️ **Security note**: the ZWG web UI is designed for personal use on a
> trusted LAN and has no authentication built in. By default it listens on
> all interfaces (`0.0.0.0`). **Do not expose it to the internet or any
> shared/untrusted network**; use `--host 127.0.0.1` to keep it local to one
> machine.
>
> ⚠️ **セキュリティに関する注意**: ZWGのWeb UIは信頼できるLAN内での個人利用を前提として設計されており、認証機能は実装されていません。既定ではすべてのネットワークインターフェース（`0.0.0.0`）で待ち受けます。**インターネットや、信頼できない/共有のネットワークには公開しないでください。** 1台のマシン内だけで使う場合は `--host 127.0.0.1` を指定してください。

This README is in English, followed by a [Japanese translation](#日本語).
このREADMEは英語の後に[日本語訳](#日本語)を掲載しています。

---

## English

### What you can do

- **Generate workouts in bulk** — ask for any number of workouts and a mix
  of primary types (recovery, endurance, tempo, threshold, VO2max,
  anaerobic, mixed); a batch of 1,000 takes about 20 seconds.
- **No AI, fully local** — workouts are built from fixed rules and random
  numbers, not by an AI model. Everything runs on the machine that hosts
  ZWG: generating needs no internet connection, account or API key, and
  your settings and results are not sent to any outside service. The same
  seed and settings give the same workouts again.
- **Standard sessions and variations** — standard templates (steady rides,
  classic intervals) plus variation axes such as over-unders, sweet spot blocks, pyramids,
  ladders, ramps, micro-intervals, surges, attacks, cadence drills and FreeRide sections,
  mixed in the shares you choose.
- **Steer the batch** — soft targets for duration, TSS and IF; warmup
  length levels; primer/opener on or off.
- **Checked before it is kept** — every candidate is re-read and measured
  (TSS, IF, zone distribution, primary type). It is kept only if it is
  classified as intended, it stays within the safety limits (duration, IF,
  time spent at high intensity, recovery length and so on), and it
  duplicates nothing in the batch.
- **Coaching text** — on-screen messages timed to the workout's structure,
  as in the official workouts.
- **Web UI** — pick options, generate, preview each candidate (power
  profile, sections, zone distribution), sort, and download the ones you
  want as `.zwo` or `.zip`. English and Japanese.

### Requirements

- Python 3.9+

### Setup

```bash
git clone <this repo>
cd zwift-workout-generator
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Quick start

1. Start the web UI:
   ```bash
   .venv/bin/python -m zwg serve            # --host 127.0.0.1 for local only, --port N
   ```
2. Open `http://localhost:8100` in a browser.
3. Set the options in the left column and press **Generate**. Tick the
   workouts you want and press **Download**: one file downloads as `.zwo`,
   several as `.zip`.

The web UI writes nothing to disk. Candidates stay in memory for the last
10 batches; a batch can have at most 500 workouts. The language switch
(日本語 / EN) is in the header.

### Web UI guide

#### Basic terms

| Term | Meaning |
|---|---|
| FTP | Functional Threshold Power: roughly the highest power you can hold for an hour. All power targets are a % of your FTP, so the same file suits any rider |
| IF | Intensity Factor: how hard the ride is as a whole, relative to FTP (1.00 = an hour at FTP) |
| TSS | Training Stress Score: total load, from IF and duration (`IF² × hours × 100`; one hour at FTP = 100) |
| Zone | Power range. Z1 up to 60%, Z2 61–75%, Z3 76–89%, Z4 90–104%, Z5 105–118%, Z6 119% FTP and above |

A workout is built in this order: **warmup → primer (sometimes) → main set →
cooldown**. The options below mostly change the main set.

#### Basics

| Option | Meaning |
|---|---|
| Count | Workouts per run, up to 500 |
| Variation ratio | Share of *variation* workouts in the batch; the rest are *standard*. See below |
| Seed | Number that fixes the random choices. The same seed with the same settings (and the same ZWG version) gives the same workouts. Blank = a new result every time; the seed used is shown above the results |
| Tag | Label written into every file, to tell generated workouts apart in tools that read tags |
| Add coaching text | Adds the on-screen messages described below |

**Standard or variation?** A *standard* workout uses the usual form of its
type: steady riding, long blocks or plain repeats. A *variation* workout adds
one twist, such as over-unders or a pyramid, called its *variation axis*. At
the default 40%, a batch of 20 has 12 standard and 8 variation workouts.
Recovery workouts are always standard.

**Coaching text** is the set of short messages Zwift shows while you ride: the
plan for the day, what comes next, the target of each effort, how many are
left, and encouragement. There are about 20–60 messages per hour, always in
English. For example:

> Rep 1/3. Hold 90% FTP for 5min at 100 rpm.

Turn it off for a quiet ride; the power and cadence targets stay the same.

#### Targets

Duration (15–180 min), TSS (5–400) and IF (0.40–1.30) are **aims for the
middle of the batch, not limits**. With a target of 60 min, expect a spread
such as 45–75 min. Leave a field blank for no target.

- The type mix comes first: a recovery ride will not reach IF 0.90.
- A value out of reach is not an error. You get the closest workouts that
  stay within the safety limits. Over 30 min, IF stays at about 1.0 or
  below, and TSS rarely goes past 200 whatever the target.
- A TSS or IF target makes generation several times slower.

#### Warmup and primer

**short / middle / long** are weights, not minutes. `short 1, middle 2` means
one third short and two thirds middle; a blank level is not used. All blank
uses the usual range. The length depends on the workout (it can come out a
little longer to fill the total time):

| Workout length | short | middle | long | All blank |
|---|---|---|---|---|
| up to 30 min | 3 min | 4–5 min | 6–7 min | 3–5 min |
| 31–45 min | 5 min | 6–8 min | 9–10 min | 5–8 min |
| 46–60 min | 5 min | 6–8 min | 10–12 min | 5–10 min |
| 61–90 min | 5–6 min | 8–10 min | 12–15 min | 8–12 min |
| over 90 min | 8–10 min | 12–15 min | 15–20 min | 10–15 min |

Recovery workouts always use 3–5 min.

**Primer/Opener** is one or a few short, hard efforts after the warmup (e.g.
3 × 30 s at 110% FTP), followed by easy riding. It wakes up the legs before
the main set.

| Choice | Meaning |
|---|---|
| auto | Added to some workouts, about 20–35% depending on the type |
| on | Added to every tempo, threshold, vo2, anaerobic and mixed workout (tempo only if its main set reaches 90% FTP) |
| off | Never added |

Recovery and endurance workouts never have one.

#### primary_type: what the workout trains

Each workout has one primary type, decided by where the load of its main set
falls. Durations and IF below are for standard workouts without targets.

| Type | Main set | Purpose | Duration | IF |
|---|---|---|---|---|
| recovery | Easy spinning in Z1 | Loosen up, recover | 30–60 min | 0.47–0.58 |
| endurance | Steady Z2, some with short easy breaks | Aerobic base | 45–120 min | 0.55–0.74 |
| tempo | Long efforts in Z3 | Sustained, moderately hard riding | 55–75 min | 0.67–0.85 |
| threshold | Efforts around FTP, Z4 | Raise the power you can hold | 50–75 min | 0.74–0.91 |
| vo2 | Repeats in Z5, up to a few minutes each | Maximal aerobic power | 40–65 min | 0.75–0.96 |
| anaerobic | Short, very hard repeats in Z6, incl. sprints | Short-burst power | 45–60 min | 0.76–1.12 |
| mixed | Two or more zones | Several abilities in one ride | 50–75 min | 0.69–0.92 |

**mixed** means that no single zone decides the workout: at least two zones
each carry a quarter or more of the main set's load. A typical one is a long
tempo or threshold block plus VO2max repeats, e.g. *19 min at 85% FTP, then
4 × 5 min at 105% FTP*.

#### Variation axes: how the workout is varied

An axis only goes to the types it fits.

| Axis (CLI key) | What it does | Example | Types |
|---|---|---|---|
| Mixed-zone (`mix`) | Several blocks, each in a different zone, or rounds of short hard repeats plus a long hold | 2 × 11 min at 80%, then 5 × 2.5 min at 115% | threshold, anaerobic, mixed |
| Over-under (`ou`) | Alternates just below and above a hard pace without a rest | 6 × (2 min at 85% + 30 s at 118%) | tempo, threshold, anaerobic, mixed |
| Sweet spot over-under (`sst`) | Alternates two powers just below FTP, without a rest, in long blocks | 2 × 30 min of 5 min at 95% + 5 min at 85% | tempo, threshold |
| Surges (`surge`) | Short accelerations inside steady riding | 20 min at 80% with 20 s at 108% every 3 min or so | endurance, tempo, threshold, anaerobic |
| Attacks (`atk`) | A hard attack joined to a steady hold without a rest: attack first, or attack at the end | 4 × (30 s at 130% + 5 min at 92%) | tempo, threshold, mixed |
| Pyramid (`pyr`) | Efforts get longer, then shorter again (or the reverse) | 4-6-8-10-8-6-4 min at 92% | threshold, vo2, anaerobic |
| Ladder (`ladder`) | Efforts change step by step in one direction, in length or in power | 4 × 3 min rising from 76% to 88% | tempo, threshold, vo2, anaerobic, mixed |
| Ramps (`ramp`) | Efforts whose power rises smoothly from start to end, sometimes also back down, or several in a row without a rest (tempo only) | 4 × 10 min rising from 85% to 95% | tempo, threshold, vo2, anaerobic, mixed |
| Micro intervals (`micro`) | Many repeats of 40 s or less with short rests | 20 × (30 s at 115% + 30 s easy) | vo2, anaerobic |
| Very high intensity (`hi`) | Compact workouts with a high IF (0.95 or more), 25–60 min | 15 × (45 s at 125% + 45 s easy) | anaerobic |
| Short (`short`) | Complete workouts in 15–30 min | 25 min with 16 × (40 s at 109% + 20 s easy) | threshold, vo2, anaerobic |
| Long ride (`long`) | 2–3 hours, mostly Z2 | 2 h 15 min with 3 × 11 min at 80% | endurance, tempo |
| Cadence drills (`cad`) | Sets a pedaling speed: slow "big gear" work or fast spinning | Alternate 65 rpm and 110 rpm at 80% | endurance, tempo, threshold, vo2, anaerobic |
| Free ride (`fr`) | A standard workout plus 1–3 sections without a power target (up to 20% of the time) | 7 min free ride after the main set | all except recovery |

**mixed and Mixed-zone are different things.** *mixed* is a type: the result,
with no dominant zone. *Mixed-zone* is an axis: the method of joining blocks
from different zones. A Mixed-zone workout can still be a threshold or
anaerobic workout when one zone dominates.

#### How the percentages work

Types are a share of the whole batch; axes are a share of the variation
workouts only.

- **Blank** = shares what is left of 100%. **0** = not used.
- The gray number in a field is its default; the % on the right is the share
  that will actually be used.
- A total above 100 is an error. If you fill in every field and the total is
  below 100, the values are scaled up to 100.

Example: vo2 `50` and all other types blank gives 50% vo2, and the other six
types share the other 50%.

#### Reading the results

- **List** — the bar height is power and the color is the zone: gray Z1, blue
  Z2, green Z3, yellow Z4, orange Z5, red Z6, hatched = free ride. The thin
  strip below is cadence: blue 100 rpm or more, orange 70 rpm or less, gray
  in between, empty = your choice. The line under the name shows standard or
  the variation axis, the style of the main set, and the tag.
- **Details** — click a row for every section in order, a larger profile with
  the 100% FTP line, the time in each zone and a description.
- **Sort** — *Best fit* puts the workouts closest to your targets first
  (without targets: the order of generation). MIN, TSS and IF sort by value.
- **Filter and download** — filter by type, tick workouts or use *Select
  shown*, then *Download*. The ⬇ button downloads a single workout.
- **Yellow note** — the batch could not follow your percentages, usually
  because the chosen axes do not fit the chosen types. Pick other axes, add a
  type that fits, or lower the variation ratio.
- **"failed n"** — no valid workout was found for that many slots. Loosen the
  targets or the type and axis choices, or try another seed.

#### Example settings

Leave everything else at its default.

| Goal | Settings |
|---|---|
| VO2max training of about an hour | vo2 `100`, target duration `60` |
| Short sessions for busy days | Variation ratio `100`, axis Short `100`; recovery, endurance, tempo and mixed `0` |
| Long weekend rides | Variation ratio `100`, endurance `100`, axis Long ride `100` |
| Threshold work with variety | Variation ratio `100`, threshold `100`, axes Over-under `50` and Pyramid `50` |

### Use the files in Zwift

On a Mac or PC, copy the `.zwo` files (unpack a `.zip` first) into your Zwift
workout folder. The last folder is your numeric Zwift ID.

- **Mac**: `Documents/Zwift/Workouts/<your Zwift ID>/`
- **PC**: right-click the Zwift **Z** icon in the notification area, choose
  *Open Logs Folder*, go up to the `Zwift` folder, then open
  `Workouts\<your Zwift ID>\`. (Zwift moved this folder in February 2026, so
  older guides may show another place.)

Restart Zwift. The workouts appear under **Workouts > Custom**, also on your
other devices. See Zwift's
[Custom Workouts](https://support.zwift.com/en_us/custom-workouts-ryGOTVEPs)
page if something has changed.

### Command line

```bash
.venv/bin/python -m zwg generate --count 50 --out ./out             # 60% standard / 40% variation
.venv/bin/python -m zwg generate --count 30 --variation-ratio 0.7 \
    --threshold 30 --vo2 20 --axis-weights short=30,hi=20,mix=10 --seed 42 --out ./out
.venv/bin/python -m zwg generate --count 20 --dry-run -v            # validate + report only
```

| Option | Default | Description |
|---|---|---|
| `--count` | required | Number of workouts to generate |
| `--variation-ratio` | `0.4` | Share of variation workouts (0–1) |
| `--recovery` … `--mixed` | 5/20/20/15/15/10/15 | % of the whole batch per primary type (`recovery endurance tempo threshold vo2 anaerobic mixed`). Unspecified types share the rest in the default proportions; a total above 100 is an error (exit 1, nothing written) |
| `--axis-weights` | 7.1 each | % of the variation slots per axis (`mix ou sst surge atk pyr ladder ramp micro hi short long cad fr`), e.g. `surge=50`. Unspecified axes share the rest equally; 0 = not used; a total above 100 is an error. Each axis only goes to the types it fits, and the report notes where a share cannot be met |
| `--seed` | time | Random seed. It is printed in the report, so a run can be reproduced |
| `--out` | `/tmp` | Output directory (or `out` in `zwg.local.json`, see below) |
| `--tag` | `zwg-generated` | Embedded `<tag>` written to every file (e.g. `my-workouts`) |
| `--duration` / `--tss` / `--if` | none | Soft targets: the batch median is pulled toward them; individual workouts vary (about ±20% / ±25% / ±0.05). Type percentages take priority. A TSS or IF target makes generation several times slower (6 candidates per workout) |
| `--no-textevents` | off | Omit coaching text |
| `--warmup-weights` | none | Warmup element length levels, e.g. `short=1,middle=2,long=1` (unlisted levels get 0). Level ranges scale with the workout length; recovery keeps its 3–5 min warmup. Unset: the usual ranges |
| `--primer` | `auto` | Primer/opener after the warmup: `auto` (odds by type), `on` (every tempo..mixed workout; tempo only with an effort >= 90% FTP), `off`. Never on recovery/endurance |
| `--dry-run` | off | Validate and report only; no files are written |
| `-v` / `--verbose` | off | Print one line per workout |

### Default output folder

To change the default of `--out`, set the `ZWG_OUT` environment variable, or
write `{"out": "/path/to/output"}` to `zwg.local.json` in the project folder
(git-ignored).

### Demo mode

`ZWG_DEMO_MODE=1` turns on these limits, for showing the web UI to the public:

| Limit | Value |
|---|---|
| Workouts per run | 30 |
| Build time per run | 20 s (the rest is skipped, with a note) |
| While another run is busy | wait 5 s, then HTTP 429 |
| Runs per client IP | 10 per 10 min |
| Runs per day, all clients | 500 |

Demo mode also turns off the dedup against the server's output folder and the
`/docs` pages. Request size (64 KB), seed, tag and weight limits apply in
every mode.

```bash
ZWG_DEMO_MODE=1 .venv/bin/python -m zwg serve
```

### License

MIT — see `LICENSE`. The bundled Barlow / Barlow Condensed fonts are under
the SIL Open Font License 1.1 (`zwg/webui/zws/fonts/OFL.txt`).

---

## 日本語

### ZWGでできること

- **ワークアウトの一括生成** — 生成数と、primary type（recovery、endurance、tempo、threshold、VO2max、anaerobic、mixed）の配分を指定して生成できます。1,000件で約20秒です。
- **AIを使わず、手元で完結** — ワークアウトはAIではなく、あらかじめ決めたルールと乱数で組み立てます。処理はすべてZWGを動かしているマシンの中で終わるので、生成にインターネット接続、アカウント、APIキーは必要なく、設定や結果が外部のサービスに送られることもありません。シードと設定が同じなら、同じ結果を再現できます。
- **標準セッションとバリエーション** — 標準のテンプレート（一定強度、定番のインターバル）に加え、オーバーアンダー、スイートスポット、ピラミッド、ラダー、ランプ、マイクロインターバル、サージ、アタック、ケイデンスドリル、FreeRideなどのバリエーション軸を、割合を指定して混ぜられます。
- **バッチの調整** — 時間、TSS、IFの目安（ソフトターゲット）、ウォームアップの長さの段階、Primer/Openerの有無を指定できます。
- **採用前の検証** — 候補はすべて読み直して計測（TSS、IF、ゾーン分布、primary type）します。判定が予定どおりで、安全のための上限（時間、IF、高強度の合計時間、休息の長さなど）に収まり、バッチ内で重複しないものだけを残します。
- **コーチング文** — 公式ワークアウトと同様に、構成に合わせた画面メッセージを入れます。
- **Web UI** — オプションを選んで生成し、各候補（パワープロファイル、区間、ゾーン分布）を確認・並べ替えし、必要なものを `.zwo` または `.zip` でダウンロードできます。英語と日本語に対応しています。

### 動作要件

- Python 3.9以上

### セットアップ

```bash
git clone <this repo>
cd zwift-workout-generator
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### クイックスタート

1. Web UIを起動します。
   ```bash
   .venv/bin/python -m zwg serve            # 1台内だけなら --host 127.0.0.1、ポートは --port N
   ```
2. ブラウザで `http://localhost:8100` を開きます。
3. 左の列でオプションを設定し、**Generate（生成）** を押します。必要なワークアウトにチェックを付けて **Download（ダウンロード）** を押すと、1件なら `.zwo`、複数なら `.zip` でダウンロードされます。

Web UIはディスクに何も書き込みません。候補は直近10バッチ分だけメモリに保持され、1バッチの上限は500件です。言語の切り替え（日本語 / EN）はヘッダーにあります。

### Web UIガイド

#### 基本の用語

| 用語 | 意味 |
|---|---|
| FTP | 約1時間維持できる最大パワーの目安です。強度はすべてFTPに対する%で書かれるので、同じファイルを誰でも使えます |
| IF | 全体のきつさをFTP比で表した値です（1.00 = FTPで1時間走ったときのきつさ） |
| TSS | IFと時間から求める、負荷の合計です（`IF² × 時間 × 100`。FTPで1時間走ると100） |
| ゾーン | パワーの範囲です。Z1は60%まで、Z2は61〜75%、Z3は76〜89%、Z4は90〜104%、Z5は105〜118%、Z6は119% FTP以上 |

ワークアウトは **ウォームアップ → Primer（入らないこともあります）→ メインセット → クールダウン** の順に組み立てます。以下のオプションで変わるのは、主にメインセットです。

#### 基本

| オプション | 意味 |
|---|---|
| 件数 | 1回に生成する数です。上限は500件です |
| バリエーション比率 | バッチの中の「バリエーション」の割合です。残りは「標準」になります（後述） |
| シード | 乱数を固定する番号です。シードと設定（およびZWGのバージョン）が同じなら、同じワークアウトになります。空欄なら毎回変わります。使われた番号は結果の上に表示されます |
| タグ | 全ファイルに書き込む目印です。タグを読み取るツールで、生成したものを見分けるために使います |
| コーチング文を入れる | 走行中の画面メッセージを入れます（後述） |

**標準とバリエーション** — 「標準」は、一定強度、長めのブロック、単純な反復など、そのタイプの定番の形です。「バリエーション」は、オーバーアンダーやピラミッドなどの変化を1つ加えたもので、この変化の種類を「バリエーション軸」と呼びます。既定の40%で20件を生成すると、標準が12件、バリエーションが8件です。recoveryは常に標準です。

**コーチング文** — 走行中にZwiftの画面に出る短いメッセージです。その日の内容、次の区間の予告、各区間の目標、残りの本数、励ましなどを、1時間に20〜60回ほど表示します。画面の言語設定にかかわらず、文は英語です。

> Rep 1/3. Hold 90% FTP for 5min at 100 rpm.（3本中1本目。90% FTP、100rpmで5分維持）

オフにするとメッセージが出なくなります。パワーとケイデンスの目標は変わりません。

#### 目標値

時間（15〜180分）、TSS（5〜400）、IF（0.40〜1.30）は、**バッチの中央値の目安で、上限ではありません**。60分と指定すると、45〜75分程度にばらつきます。空欄なら目標なしです。

- タイプの割合が優先です。たとえば、recoveryがIF 0.90になることはありません。
- 届かない値を入れてもエラーにはならず、安全のための上限の範囲で最も近いものを生成します。30分を超えるワークアウトのIFは約1.0まで、TSSはどの目標値でも200を超えることはほとんどありません。
- TSSまたはIFを指定すると、生成が数倍遅くなります。

#### ウォームアップとPrimer

**short / middle / long** に入れるのは、分数ではなく重みです。`short 1、middle 2` なら、3分の1がshort、3分の2がmiddleになります。空欄の段階は使いません。すべて空欄なら通常の範囲です。実際の長さはワークアウトの時間で決まります（合計時間を合わせるため、少し長くなることがあります）。

| ワークアウトの時間 | short | middle | long | すべて空欄 |
|---|---|---|---|---|
| 30分まで | 3分 | 4〜5分 | 6〜7分 | 3〜5分 |
| 31〜45分 | 5分 | 6〜8分 | 9〜10分 | 5〜8分 |
| 46〜60分 | 5分 | 6〜8分 | 10〜12分 | 5〜10分 |
| 61〜90分 | 5〜6分 | 8〜10分 | 12〜15分 | 8〜12分 |
| 90分超 | 8〜10分 | 12〜15分 | 15〜20分 | 10〜15分 |

recoveryは常に3〜5分です。

**Primer/Opener** — ウォームアップの後に入れる、1〜数本の短く強い刺激です（例: 110% FTPで30秒×3本）。その後に楽な区間をはさみます。メインセットの前に脚を目覚めさせるためのものです。

| 選択肢 | 意味 |
|---|---|
| auto | 一部に入ります（タイプにより約20〜35%） |
| on | tempo、threshold、vo2、anaerobic、mixedのすべてに入ります（tempoは、メインセットに90% FTP以上の区間がある場合のみ） |
| off | 入れません |

recoveryとenduranceには入りません。

#### primary_type: 何を鍛えるか

どのワークアウトにもprimary typeが1つ付きます。メインセットの負荷がどのゾーンに集まるかで決まります。下の時間とIFは、目標値を指定しない標準ワークアウトの範囲です。

| タイプ | メインセット | 狙い | 時間 | IF |
|---|---|---|---|---|
| recovery | Z1で楽に回す | 疲労回復 | 30〜60分 | 0.47〜0.58 |
| endurance | Z2の一定走。短い休みをはさむものもあります | 有酸素の土台づくり | 45〜120分 | 0.55〜0.74 |
| tempo | Z3の長い区間 | ややきつい強度の持続力 | 55〜75分 | 0.67〜0.85 |
| threshold | FTP前後（Z4）の区間 | 維持できるパワーの向上 | 50〜75分 | 0.74〜0.91 |
| vo2 | Z5の反復。1本は長くて数分 | 最大有酸素パワーの向上 | 40〜65分 | 0.75〜0.96 |
| anaerobic | Z6の短く非常にきつい反復。スプリントを含みます | 短時間の高出力 | 45〜60分 | 0.76〜1.12 |
| mixed | 2つ以上のゾーン | 1回で複数の能力を鍛える | 50〜75分 | 0.69〜0.92 |

**mixedとは** — 1つのゾーンに偏らないワークアウトです。メインセットの負荷の4分の1以上を占めるゾーンが、2つ以上あります。典型は、tempoやthresholdの長いブロックとVO2maxの反復の組み合わせです（例: 85% FTPで19分、続けて105% FTPで5分×4本）。

#### バリエーション軸: どう変化をつけるか

各軸は、対応するタイプにだけ入ります。

| 軸（CLIのキー） | 内容 | 例 | 対応するタイプ |
|---|---|---|---|
| Mixed-zone（`mix`） | ゾーンの異なるブロックを複数つなげます。短く強い反復と長い一定走を1組にして、何周か繰り返す形もあります | 80%で11分×2本、続けて115%で2分半×5本 | threshold, anaerobic, mixed |
| Over-under（`ou`） | きつい強度の少し下と上を、休まず交互に繰り返します | （85%で2分＋118%で30秒）×6 | tempo, threshold, anaerobic, mixed |
| Sweet spot over-under（`sst`） | FTPより少し低い2つの強度を、休まず交互に長く続けます | （95%で5分＋85%で5分）×3 を2ブロック | tempo, threshold |
| Surges（`surge`） | 一定走の途中に、短い加速を入れます | 80%で20分の間、約3分ごとに108%で20秒 | endurance, tempo, threshold, anaerobic |
| Attacks（`atk`） | 強いアタックと一定走を、休まずにつなぎます。アタックから始める形と、最後にアタックする形があります | （130%で30秒＋92%で5分）×4 | tempo, threshold, mixed |
| Pyramid（`pyr`） | 区間が段階的に長くなり、また短くなります（逆もあります） | 92%で4-6-8-10-8-6-4分 | threshold, vo2, anaerobic |
| Ladder（`ladder`） | 区間の長さまたは強度が、一方向に段階的に変わります | 3分×4段で76%から88%へ上げる | tempo, threshold, vo2, anaerobic, mixed |
| Ramps（`ramp`） | 1本の中で強度が滑らかに上がり続けます。上がってから下がる形や、休まず続けて何度も上る形（tempoのみ）もあります | 10分で85%から95%へ上げる×4本 | tempo, threshold, vo2, anaerobic, mixed |
| Micro intervals（`micro`） | 40秒以下の区間を、短い休みをはさんで何度も繰り返します | （115%で30秒＋楽に30秒）×20 | vo2, anaerobic |
| Very high intensity（`hi`） | 25〜60分で、IFが高い（0.95以上）ワークアウトです | （125%で45秒＋楽に45秒）×15 | anaerobic |
| Short（`short`） | 15〜30分で完結します | 全体25分で（109%で40秒＋楽に20秒）×16 | threshold, vo2, anaerobic |
| Long ride（`long`） | 2〜3時間で、大半はZ2です | 2時間15分の中に80%で11分×3本 | endurance, tempo |
| Cadence drills（`cad`） | 回転数を指定します。重いギアの低回転や、速い高回転です | 80%のまま65rpmと110rpmを交互に | endurance, tempo, threshold, vo2, anaerobic |
| Free ride（`fr`） | 標準のワークアウトに、パワー目標のない区間を1〜3つ加えます（時間の20%まで） | メインセットの後に7分の自由走行 | recovery以外すべて |

**mixedとMixed-zoneは別のものです。** mixedはタイプで、「1つのゾーンに偏らない」という結果を表します。Mixed-zoneは軸で、「ゾーンの異なるブロックをつなげる」という作り方を表します。Mixed-zoneで作っても、1つのゾーンの負荷が大きければ、タイプはthresholdやanaerobicになります。

#### 割合（%）の決まり方

タイプの割合はバッチ全体に対するもの、軸の割合はバリエーションの分だけに対するものです。

- **空欄** は、100%の残りを分け合います。**0** は使いません。
- 入力欄の薄い数字は既定値、右側の%は実際に使われる割合です。
- 合計が100を超えるとエラーです。すべての欄を埋めて合計が100に満たないときは、100になるように拡大します。

例: vo2に `50` と入れ、他のタイプを空欄にすると、vo2が50%になり、他の6タイプが残りの50%を分け合います。

#### 結果の見方

- **一覧** — グラフの高さはパワー、色はゾーンです（灰 Z1、青 Z2、緑 Z3、黄 Z4、橙 Z5、赤 Z6、斜線は自由走行）。下の細い帯はケイデンスで、青は100rpm以上、橙は70rpm以下、灰はその間、帯なしは指定なしです。名前の下には、標準（standard）またはバリエーション軸、メインセットの形式、タグが並びます。
- **詳細** — 行をクリックすると、全区間の一覧、100% FTPの線が入った大きなグラフ、ゾーンごとの時間、説明文が開きます。
- **並べ替え** — 「適合順」は、目標値に近い順です（目標値がなければ生成順）。MIN、TSS、IFは値の順に並べます。
- **絞り込みとダウンロード** — タイプで絞り込み、チェックを付けるか「表示中を全選択」を使い、「ダウンロード」を押します。⬇ ボタンなら1件だけダウンロードできます。
- **黄色の注意** — 指定した割合どおりにできなかったという意味です。主な原因は、選んだ軸が選んだタイプに対応していないことです。別の軸を選ぶ、対応するタイプを加える、バリエーション比率を下げる、のいずれかを試してください。
- **「生成失敗 n件」** — 条件を満たすワークアウトが見つからなかった数です。目標値やタイプ、軸の指定をゆるめるか、シードを変えてください。

#### 設定例

書いていない項目は既定値のままにします。

| 目的 | 設定 |
|---|---|
| 1時間前後のVO2maxトレーニング | vo2 `100`、目標時間 `60` |
| 忙しい日の短時間メニュー | バリエーション比率 `100`、軸のShort `100`、recovery・endurance・tempo・mixedは `0` |
| 週末のロングライド | バリエーション比率 `100`、endurance `100`、軸のLong ride `100` |
| 変化のあるthreshold | バリエーション比率 `100`、threshold `100`、軸のOver-under `50` とPyramid `50` |

### Zwiftで使う

MacまたはPCで、`.zwo` ファイルをZwiftのワークアウト用フォルダにコピーします（`.zip` は先に展開してください）。最後のフォルダ名は、数字のZwift IDです。

- **Mac**: `書類（Documents）/Zwift/Workouts/<Zwift ID>/`
- **PC**: 通知領域にあるZwiftの **Z** アイコンを右クリックして「Open Logs Folder」を選び、1つ上の `Zwift` フォルダに移動して `Workouts\<Zwift ID>\` を開きます（2026年2月に場所が変わったため、古い解説とは異なることがあります）。

Zwiftを再起動すると、**Workouts > Custom** に表示されます。他の端末でも使えます。手順が変わっている場合は、Zwift公式の [Custom Workouts](https://support.zwift.com/en_us/custom-workouts-ryGOTVEPs)（英語）を参照してください。

### コマンドライン

```bash
.venv/bin/python -m zwg generate --count 50 --out ./out             # 標準60% / バリエーション40%
.venv/bin/python -m zwg generate --count 30 --variation-ratio 0.7 \
    --threshold 30 --vo2 20 --axis-weights short=30,hi=20,mix=10 --seed 42 --out ./out
.venv/bin/python -m zwg generate --count 20 --dry-run -v            # 検証とレポートのみ
```

| オプション | 既定値 | 説明 |
|---|---|---|
| `--count` | 必須 | 生成するワークアウトの数 |
| `--variation-ratio` | `0.4` | バリエーションの割合（0〜1） |
| `--recovery` … `--mixed` | 5/20/20/15/15/10/15 | primary typeごとの割合（%、`recovery endurance tempo threshold vo2 anaerobic mixed`）。指定しなかったタイプは、残りを既定の比率で分け合います。合計が100を超えるとエラーです（終了コード1、何も書き込みません） |
| `--axis-weights` | 各7.1 | バリエーション枠の中での軸ごとの割合（%、`mix ou sst surge atk pyr ladder ramp micro hi short long cad fr`）。例: `surge=50`。指定しなかった軸は残りを均等に分け合います。0 で使いません。合計が100を超えるとエラーです。各軸は対応するタイプにしか入らないため、割合どおりにならないときはレポートに注意が出ます |
| `--seed` | 時刻 | 乱数シード。レポートに表示されるので、同じ結果を再現できます |
| `--out` | `/tmp` | 出力先（`zwg.local.json` の `out` でも指定できます。後述） |
| `--tag` | `zwg-generated` | 各ファイルに埋め込む `<tag>`（例: `my-workouts`） |
| `--duration` / `--tss` / `--if` | なし | ソフトターゲット: バッチの中央値をこの値に寄せます。個々のワークアウトはばらつきます（約±20% / ±25% / ±0.05）。タイプの割合が優先です。TSSまたはIFを指定すると生成が数倍遅くなります（1件につき候補6件） |
| `--no-textevents` | オフ | コーチング文を入れません |
| `--warmup-weights` | なし | ウォームアップ要素の長さの段階の重み。例: `short=1,middle=2,long=1`（書かなかった段階は0）。各段階の範囲はワークアウトの長さに応じて変わります。recoveryは3〜5分のままです。未指定なら通常の範囲です |
| `--primer` | `auto` | ウォームアップ後のPrimer/Opener: `auto`（タイプごとの確率）、`on`（tempo〜mixedのすべて。tempoは90% FTP以上の区間がある場合のみ）、`off`。recovery/enduranceには入れません |
| `--dry-run` | オフ | 検証とレポートだけを行い、ファイルは書き込みません |
| `-v` / `--verbose` | オフ | ワークアウトを1件ずつ1行で表示します |

### 既定の出力先

`--out` の既定値を変えるには、環境変数 `ZWG_OUT` を設定するか、プロジェクトのフォルダに `zwg.local.json`（Gitの管理対象外）を作り、`{"out": "/path/to/output"}` と書いてください。

### デモモード

`ZWG_DEMO_MODE=1` を設定すると、Web UI を公開するときのための次の制限がかかります。

| 制限 | 値 |
|---|---|
| 1 回あたりの件数 | 30 件 |
| 1 回あたりの生成時間 | 20 秒（残りは打ち切り、注意を表示） |
| 他の生成が実行中のとき | 5 秒待ち、空かなければ HTTP 429 |
| 接続元 IP ごとの回数 | 10 分で 10 回 |
| 全体の 1 日の回数 | 500 回 |

デモモードでは、サーバーの出力フォルダとの重複チェックと `/docs` ページも
無効になります。リクエストの大きさ（64KB）、seed、タグ、重みの制限は、
どのモードでもかかります。

```bash
ZWG_DEMO_MODE=1 .venv/bin/python -m zwg serve
```

### ライセンス

MIT — `LICENSE` を参照してください。同梱しているフォント Barlow / Barlow Condensed は SIL Open Font License 1.1 に従います（`zwg/webui/zws/fonts/OFL.txt`）。
