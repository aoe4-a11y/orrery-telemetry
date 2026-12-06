# 既存 fleet を保った 2026.11.30 更新候補

この fork は本家 2026.11.30 の上で、現用 fleet の入口に必要な差分だけを保持する。
実環境への導入とサービスの切替は head が行う。隔離した HOME 以外で検証用 installer を実行しない。

- 既存の versioned lifecycle dispatcher を検出した導入では、spawn・cleanup・preregister の入口を SHA 照合した控えから保持する。本家の新しい入口は `.upstream` 側に置き、`AGENTSTACK_FLEET_SPAWN=upstream` の明示選択で利用する。既存の release、runtime、token を移行しない。新規導入にはこの保持を適用しない。
- インストール済み `agentstack-memory-budget` がある環境では、top-level 起動、spawn、resume、global runtime の実行前にその admission を通す。明示 fleet mode で gate が無い場合は exit 75 にする。
- 管理対象以外の既存 `env.sh` の export は、実行せず literal として保持する。管理対象の新しい値が優先する。
- `fetch_inbox(message_id=...)` を recipient scope のまま取得し、bound proxy は `body_next_offset` を使って本文を復元できる。未対応 backend には明示的に失敗する。
- audit の既存世代を上書きしない。tmux watcher の切替は session 名の完全一致だけを閉じる。
- roster の process model と最新 contract title、Codex の空白入り model footer を保持する。本家にある background-terminal と watcher recovery は再利用する。

実際の導入前に、その環境の code hash、既存設定、現用席、予約、heavy job、Simulator 貸出、未読数を head が照合する。Mail を keep する導入と update する切替を分け、tmux の席と既存 connection がそれぞれ残ることを確認する。Mail の健康だけで、稼働席の再接続成功とは扱わない。

既存 dispatcher の控えは `backups/fleet-compat-*/manifest.json` にある。失敗時はその SHA を照合してから、head が保存した導入前 payload と service render に戻す。installer は本家の Mail backup-before-stop と rollback を使う。実環境の無停止・全 connection 復帰は、この候補だけでは未測定である。
