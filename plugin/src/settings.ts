import { App, PluginSettingTab, Setting } from "obsidian";
import type ArtMapPlugin from "./main";
import { MapTileStyle } from "./types";

export class ArtMapSettingTab extends PluginSettingTab {
  constructor(app: App, private plugin: ArtMapPlugin) {
    super(app, plugin);
  }

  display(): void {
    const { containerEl } = this;
    containerEl.empty();

    containerEl.createEl("h2", { text: "ArtMap 設定" });

    new Setting(containerEl)
      .setName("データフォルダ（Vault 相対パス）")
      .setDesc(
        "クローラが出力する exhibitions.json・thumbs/ と、クリップ状態 user_state.json の格納先です（既定: .artmap）。"
      )
      .addText((text) =>
        text
          .setPlaceholder(".artmap")
          .setValue(this.plugin.settings.dataDir)
          .onChange(async (value) => {
            this.plugin.settings.dataDir = value.trim() || ".artmap";
            await this.plugin.saveSettings();
          })
      );

    new Setting(containerEl)
      .setName("鑑賞ノートの保存先フォルダ")
      .setDesc("展覧会カードから鑑賞メモ用 Markdown ノートを作成する際の Vault 内フォルダ名です。")
      .addText((text) =>
        text
          .setPlaceholder("Exhibitions")
          .setValue(this.plugin.settings.notesDir)
          .onChange(async (value) => {
            this.plugin.settings.notesDir = value.trim() || "Exhibitions";
            await this.plugin.saveSettings();
          })
      );

    new Setting(containerEl)
      .setName("サムネイル画像のフィット方式")
      .setDesc(
        "全体表示（contain）は縦長チラシ・横長画像を問わず文字切れを防ぎます。枠いっぱい（cover）は A4 枠を埋めます。"
      )
      .addDropdown((dd) =>
        dd
          .addOption("contain", "全体表示（文字切れなし・推奨）")
          .addOption("cover", "枠いっぱい（トリミングあり）")
          .setValue(this.plugin.settings.imageFit)
          .onChange(async (val) => {
            this.plugin.settings.imageFit = val as "contain" | "cover";
            await this.plugin.saveSettings();
            this.plugin.refreshOpenViews();
          })
      );

    new Setting(containerEl)
      .setName("カードの最小幅（px）")
      .setDesc("デスクトップ一覧でのカードサイズ感（140〜280px）。モバイル画面では自動的に2列表示になります。")
      .addSlider((slider) =>
        slider
          .setLimits(140, 280, 5)
          .setValue(this.plugin.settings.cardMinWidth)
          .setDynamicTooltip()
          .onChange(async (val) => {
            this.plugin.settings.cardMinWidth = val;
            await this.plugin.saveSettings();
            this.plugin.refreshOpenViews();
          })
      );

    new Setting(containerEl)
      .setName("終了間近とみなす残り日数")
      .setDesc("残りこの日数以内の展覧会に「残りN日」バッジを付け、終了間近フィルタに含めます。")
      .addSlider((slider) =>
        slider
          .setLimits(3, 30, 1)
          .setValue(this.plugin.settings.endingSoonDays)
          .setDynamicTooltip()
          .onChange(async (val) => {
            this.plugin.settings.endingSoonDays = val;
            await this.plugin.saveSettings();
            this.plugin.refreshOpenViews();
          })
      );

    new Setting(containerEl)
      .setName("地図データソース・配色")
      .setDesc(
        "Vault 内 .artmap/kanto.pmtiles が存在する場合は完全オフラインのベクタ地図を描画します（未配置時は OpenStreetMap 標準タイルへ自動フォールバック）。"
      )
      .addDropdown((dd) =>
        dd
          .addOption("local-auto", "ローカル OSM ベクタ地図（Obsidian テーマ自動追従・推奨）")
          .addOption("local-light", "ローカル OSM ベクタ地図（ライト固定）")
          .addOption("local-dark", "ローカル OSM ベクタ地図（ダーク固定）")
          .addOption("local-grayscale", "ローカル OSM ベクタ地図（グレースケール）")
          .addOption("osm", "OpenStreetMap オンライン標準タイル")
          .setValue(this.plugin.settings.mapTileStyle)
          .onChange(async (val) => {
            this.plugin.settings.mapTileStyle = val as MapTileStyle;
            await this.plugin.saveSettings();
            this.plugin.refreshOpenViews();
          })
      );
  }
}
