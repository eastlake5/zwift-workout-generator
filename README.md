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

This README is in English, followed by a Japanese translation.
このREADMEは英語の後に日本語訳を掲載しています。

---

## English

### What you can do

- **Generate workouts in bulk** — ask for any number of workouts and a mix
  of primary types (recovery, endurance, tempo, threshold, VO2max,
  anaerobic, mixed); a batch of 1,000 takes about 20 seconds.
- **Standard sessions and variations** — standard templates (steady rides,
  classic intervals) plus variation axes such as over-unders, pyramids,
  ladders, micro-intervals, surges, cadence drills and FreeRide sections,
  mixed in the shares you choose.
- **Steer the batch** — soft targets for duration, TSS and IF; warmup
  length levels; primer/opener on or off.
- **Checked before it is kept** — every candidate is re-read and measured
  (TSS, IF, zone distribution, primary type). It is kept only if it is
  classified as intended, it passes the hard constraints (H1–H11) and the
  coaching rules, and it duplicates nothing in the official workouts or in
  the batch.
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
| `--axis-weights` | 9.1 each | % of the variation slots per axis (`mix ou surge pyr ladder micro hi short long cad fr`), e.g. `surge=50`. Unspecified axes share the rest equally; 0 = not used; a total above 100 is an error. Each axis only goes to the types it fits, and the report notes where a share cannot be met |
| `--seed` | time | Random seed. It is printed in the report, so a run can be reproduced |
| `--out` | `/tmp` | Output directory (or `out` in `zwg.local.json`, see below) |
| `--tag` | `zwg-generated` | Embedded `<tag>` written to every file (e.g. `my-workouts`) |
| `--duration` / `--tss` / `--if` | none | Soft targets: the batch median is pulled toward them; individual workouts vary (about ±20% / ±25% / ±0.05). Type percentages take priority. A TSS or IF target makes generation several times slower (6 candidates per workout) |
| `--no-textevents` | off | Omit coaching text |
| `--warmup-weights` | none | Warmup element length levels, e.g. `short=1,middle=2,long=1` (unlisted levels get 0). Level ranges scale with the workout length; recovery keeps its 3–5 min warmup. Unset: the usual ranges |
| `--primer` | `auto` | Primer/opener after the warmup: `auto` (odds by type), `on` (every tempo..mixed workout; tempo only with an effort >= 90% FTP), `off`. Never on recovery/endurance |

### Check against the official workouts

Generated workouts are kept original by checking them against a
content-hash index of the official workouts, `data/corpus_hashes.txt`
(hashes only, no workout content). It is bundled, so nothing else is needed
to generate.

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
- **標準セッションとバリエーション** — 標準のテンプレート（一定強度、定番のインターバル）に加え、オーバーアンダー、ピラミッド、ラダー、マイクロインターバル、サージ、ケイデンスドリル、FreeRideなどのバリエーション軸を、割合を指定して混ぜられます。
- **バッチの調整** — 時間、TSS、IFの目安（ソフトターゲット）、ウォームアップの長さの段階、Primer/Openerの有無を指定できます。
- **採用前の検証** — 候補はすべて読み直して計測（TSS、IF、ゾーン分布、primary type）します。判定が予定どおりで、ハード制約（H1〜H11）とコーチング文の規則を満たし、公式ワークアウトやバッチ内と重複しないものだけを残します。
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
| `--axis-weights` | 各9.1 | バリエーション枠の中での軸ごとの割合（%、`mix ou surge pyr ladder micro hi short long cad fr`）。例: `surge=50`。指定しなかった軸は残りを均等に分け合います。0 で使いません。合計が100を超えるとエラーです。各軸は対応するタイプにしか入らないため、割合どおりにならないときはレポートに注意が出ます |
| `--seed` | 時刻 | 乱数シード。レポートに表示されるので、同じ結果を再現できます |
| `--out` | `/tmp` | 出力先（`zwg.local.json` の `out` でも指定できます。後述） |
| `--tag` | `zwg-generated` | 各ファイルに埋め込む `<tag>`（例: `my-workouts`） |
| `--duration` / `--tss` / `--if` | なし | ソフトターゲット: バッチの中央値をこの値に寄せます。個々のワークアウトはばらつきます（約±20% / ±25% / ±0.05）。タイプの割合が優先です。TSSまたはIFを指定すると生成が数倍遅くなります（1件につき候補6件） |
| `--no-textevents` | オフ | コーチング文を入れません |
| `--warmup-weights` | なし | ウォームアップ要素の長さの段階の重み。例: `short=1,middle=2,long=1`（書かなかった段階は0）。各段階の範囲はワークアウトの長さに応じて変わります。recoveryは3〜5分のままです。未指定なら通常の範囲です |
| `--primer` | `auto` | ウォームアップ後のPrimer/Opener: `auto`（タイプごとの確率）、`on`（tempo〜mixedのすべて。tempoは90% FTP以上の区間がある場合のみ）、`off`。recovery/enduranceには入れません |

### 公式ワークアウトとの重複チェック

生成したワークアウトが公式ワークアウトと重複しないよう、公式ワークアウトのcontent hashの索引 `data/corpus_hashes.txt` と照合します（ハッシュ値のみで、ワークアウトの内容は含みません）。この索引は同梱しているので、生成には他に何も必要ありません。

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
