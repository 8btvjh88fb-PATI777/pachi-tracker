# PACHI TRACKER 最新機種自動更新セット

## できること
- パチンコ・パチスロ両方の新台カレンダーを取得
- 毎日午前6時（日本時間）にGitHub Actionsで更新
- 当月・翌月・2か月先の3か月分をJSONに保存
- 取得に失敗した場合は既存JSONを上書きしない
- アプリは `data/new-machines.json` を読み込み、最終更新日時を表示

## GitHubへの配置
このセットの中身を、PACHI TRACKERのGitHubリポジトリの一番上（index.htmlがある場所）に配置してください。
`.github` フォルダは隠しフォルダですが、そのままアップロードしてください。

## 最初の更新
1. GitHubリポジトリの **Actions** タブを開く
2. 左側の **Update pachinko and slot machine calendar** を選ぶ
3. **Run workflow** → 緑色の **Run workflow** を押す
4. 実行が成功したら `data/new-machines.json` が更新されます

## 毎日の更新
GitHub Actionsが毎日午前6時（日本時間）に自動実行します。
GitHubの仕様により、混雑時は開始が遅れることがあります。

## 注意
- 新台情報の取得元はDMMぱちタウンの公開カレンダーです。ページ構成変更やアクセス制限で取得できない日は、既存JSONを保持します。
- GitHub Pagesで公開している場合、更新JSONがブラウザに残らないよう `cache: no-store` で読み込みます。
- GitHubのリポジトリ設定でActionsが無効になっていないことを確認してください。
