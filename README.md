# artmap

関東圏の美術館・博物館（収録 57 館）の展覧会情報とチラシ（PDF 表裏／メインビジュアル）を定期巡回し、Obsidian 上で一覧・地図表示するセルフホスト型ツール。

## アーキテクチャ概要

Syncthing 等による Obsidian Vault 同期をそのままデータ配信・状態同期基盤として利用する。ファイル競合を防ぐため、PC 側のクローラが書き込むファイルと PC・モバイル双方の UI が書き込むファイルを物理的に分離している。

- **収集バッチ (`crawler/`)**: Python 3 + BeautifulSoup (`lxml`) + `pdftoppm` + Pillow。
  - `1館 = 1パーサモジュール` (`crawler/parsers/<venue_id>.py`) の決定論的パーサ構成。
  - 詳細ページ上の PDF リンクからチラシ・リーフレットを判別（出品目録やプレスリリースを除外）し、1ページ目（表面）と2ページ目（裏面）を WebP サムネイル化する。チラシ PDF がない場合はメインビジュアル画像 → OGP 画像の順にフォールバックする。
  - サイト構造変更等で抽出件数が 0 件になった場合や例外発生時は、その館の既存レコードを消さずに保持し、生 HTML フィクスチャを `.cache/artmap/fixtures/<venue_id>/latest.html`（Vault 外）に保存する。
- **Vault 内データ配置 (`<Vault>/.artmap/`)**:
  - `exhibitions.json`: クローラのみがアトミックに書き出す展覧会・館マスタ。
  - `thumbs/<id>_p1.webp`, `thumbs/<id>_p2.webp`: チラシ表面・裏面サムネイル。
  - `kanto.pmtiles`: 関東全域（箱根・横須賀〜千葉・水戸）のオフライン OpenStreetMap ベクタ地図アーカイブ（単一ファイル、既定 `maxzoom=13` で約 72 MB、`maxzoom=14` で約 158 MB）。
  - `user_state.json`: Obsidian プラグインのみが読み書きするクリップ・非表示・鑑賞ノート紐付け状態。
- **Obsidian プラグイン (`plugin/` -> `dist/artmap/`)**: TypeScript + Leaflet + `protomaps-leaflet` (`pmtiles`)。
  - PC (Electron) とモバイル (Capacitor WebView) の双方で `app.vault.adapter` 経由で動作（`isDesktopOnly: false`）。
  - **チラシ一覧モード**: A4 縦比率グリッド、開催中／今週末／終了間近／開催予定／クリップ済／エリア／キーワード絞り込み。
  - **詳細モーダル**: チラシ表面・裏面（2ページ PDF がある場合）のワンタップ切り替え（キーボード `f` / 左右矢印対応）、拡大表示、公式サイト遷移、クリップ・非表示切替、鑑賞メモ用 Markdown ノートの自動生成・オープン。
  - **地図モード**: `.artmap/kanto.pmtiles` から外部通信・API キー一切不要で日本語ベクタ地図を描画（Obsidian のライト／ダークテーマに自動追従、未配置時は OpenStreetMap 標準タイルにフォールバック）。同一館の複数展覧会を件数バッジ付き1ピンに集約し、ピン選択で下部ドロワーにその館のチラシカードを一覧表示。

## セットアップと使い方

### 1. プラグイン配置・関東オフライン地図抽出・初回クロールの一括実行

```bash
make deploy VAULT=/path/to/your/ObsidianVault
```

- `<Vault>/.obsidian/plugins/artmap/` に `manifest.json`・`main.js`・`styles.css` が配置される。
- `<Vault>/.artmap/kanto.pmtiles` が未作成の場合、Protomaps の日次 OpenStreetMap ビルドから関東圏のみを HTTP Range リクエストで切り出して保存する（建物形状や細街路まで含めたい場合は `make fetch-map VAULT=... MAP_MAXZOOM=14` で上書き可能）。
- Obsidian の設定 → コミュニティプラグインから `ArtMap` を有効化する。

### 2. 展覧会・チラシデータの収集

```bash
make crawl VAULT=/path/to/your/ObsidianVault
```

個別館のみテスト実行する場合や対象館一覧を確認する場合:

```bash
python3 -m crawler --list-venues
python3 -m crawler --vault /path/to/your/ObsidianVault --venue tnm --venue tobikan
```

### 3. 日次自動巡回 (`systemd --user`)

Arch Linux 等で毎日自動更新する場合:

```bash
mkdir -p ~/.config/systemd/user
echo "ARTMAP_VAULT_DIR=/path/to/your/ObsidianVault" > ~/.config/artmap.env
cp systemd/artmap-crawl.service systemd/artmap-crawl.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now artmap-crawl.timer
```

## パーサの保守

サイトリニューアル等で特定館の抽出が失敗すると、ログに `WARN` が出力され `.cache/artmap/fixtures/<venue_id>/latest.html` に取得時の HTML が保存される。該当 HTML と `crawler/parsers/<venue_id>.py` をコーディングエージェントに渡すことで、他館に影響を与えずに該当パーサのみ更新できる。
