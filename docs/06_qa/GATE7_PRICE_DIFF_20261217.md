# Gate 7 價量母體差異查核（2026-12-17）

12/09 Rule 名單 1,931 檔與 12/17 兩市日價投影有 1,911 檔交集。原有 20 個未匹配代碼中，16 個在 TPEx 日間原始行情有零成交列，4 個在兩市場的已保存日價回應均未找到。這一批查核只涵蓋 12/17，證券生命週期與正式 PIT 資格仍待驗。

| 代碼 | 11 月名錄名稱與市場 | 12/08–16 本機末筆交易列 | 12/17 原始日價 |
|---|---|---|---|
| 1813 | 寶利徠 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 2073 | 雄順 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 2937 | 集雅社 TPEx | 12/14 | 零成交，OHLC 缺價 |
| 3085 | 新零售 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 3492 | 長盛 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 4305 | 世坤 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 4413 | 飛寶企業 TPEx | 12/14 | 零成交，OHLC 缺價 |
| 4535 | 至興 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 4806 | 桂田文創 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 5345 | 馥鴻 TPEx | 12/10 | 零成交，OHLC 缺價 |
| 5520 | 力泰 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 6108 | 競國 TWSE | 12/09 | 無列，原因未證 |
| 6141 | 柏承 TWSE | 12/09 | 無列，原因未證 |
| 6198 | 瑞築 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 6212 | 理銘 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 6870 | 騰雲 TPEx | 12/16 | 無列，原因未證 |
| 7753 | 星亞 TPEx | 12/16 | 零成交，OHLC 缺價 |
| 8084 | 巨虹 TPEx | 窗內無列 | 無列，原因未證 |
| 8444 | 綠河-KY TPEx | 12/16 | 零成交，OHLC 缺價 |
| 9960 | 邁達康 TPEx | 12/16 | 零成交，OHLC 缺價 |

### 核對範圍與證據

- 第一輪按證券代碼讀 12/08、09、10、11、14、15、16、17 兩市交易 CSV，以及 11 月公司名錄。名錄 SHA-256 為 `9b85d1af50b08f6ad51996025ee21f9080bff981ac9579f38e866d52593c94aa`，與來源描述一致。名錄只支援當時的分類線索，來源標記 `pit_eligible=false`。末筆是指定短窗內最後出現的正量列。 [TWSE CSV 目錄](F:/Min/Python/Project/FA_Data/daily_price) · [TPEx CSV 目錄](F:/Min/Python/Project/FA_Data/daily_price_tpex) · [名錄來源描述](F:/Min/Python/Project/FA_Data/meta_data/companies.csv.source.json)
- 第二輪逐表核對兩市原始 response 的代碼欄，檔案雜湊符合投影清單。16 檔的成交股數、金額與筆數原始值均為 0，且 OHLC 為缺價記號。TPEx 原件範圍為每日收盤行情、不含定價，因此結論限該端點。 [TWSE 原件](F:/Min/Python/Project/FA_Data/output/scheduled/daily_price_source_custody/twse/20261217/500d6d1033035598/raw_response.bin) · [TPEx 原件](F:/Min/Python/Project/FA_Data/output/scheduled/daily_price_source_custody/tpex/20261217/6532e75d9bb10c5a/raw_response.bin)
- 另以 12/17 官方事件封包交叉查四個來源無列代碼。canonical SHA-256 與發布收據一致。對 20 檔未匹配代碼，未找到生效時間或可得時間自 12/10 起的匹配事件。封包涵蓋範圍無法證明事件不存在。保留四檔待核，待具備掛牌、櫃轉市、終止或暫停交易的同日官方原件與版本時鐘，才恢復調查。 [官方事件發布收據](F:/Min/Python/Project/FA_Data/output/scheduled/official_market_events/20261217T205002+0800-6493e8072cee4123a33ce5527200c086.json)

### Gate 5 與前向處理

後續以股票代號與停復牌日期查公開公告。下表補充原件無列的原因。保留原始分母與當日日價缺列狀態。公告內容可支持停買賣判讀，正式 PIT 仍需保存可得時鐘、版本及接線收據。

| 代號 | 12/17 差異判讀 | 證據 |
|---|---|---|
| 6108 | 現金減資換發，12/10–17 停止買賣，12/18 復牌。原始公告版本待入證 | [公司公告轉載](https://tw.stock.yahoo.com/quote/6108/announcement) · [停復牌日期](https://www.sinotrade.com.tw/richclub/hotstock/%E8%82%A1%E7%A5%A8%E6%9A%AB%E5%81%9C%E4%BA%A4%E6%98%93-%E5%81%9C%E7%89%8C-%E6%9C%83%E6%80%8E%E6%A8%A3-%E6%9C%AC%E9%80%B1%E6%9A%AB%E5%81%9C%E4%BA%A4%E6%98%93%E5%90%8D%E5%96%AE-%E5%8E%9F%E5%9B%A0-%E8%A6%8F%E5%AE%9A-%E6%81%A2%E5%BE%A9%E6%99%82%E9%96%93-%E6%9F%A5%E8%A9%A2%E7%AE%A1%E9%81%93%E4%B8%80%E6%AC%A1%E7%9C%8B-6b0fea7cc23a3300938aac64) |
| 6141 | 減資彌補虧損，舊股 12/10 起停止上市買賣，新股 12/21 開始上市買賣 | [證交所 11/20 公告](https://wwwc.twse.com.tw/zh/announcement/announcement/detail.html?2E6023ECE48F11F19A80005056BE3760=) |
| 6870 | 面額變更，舊股 12/17–25 停止櫃檯買賣。原始公告版本待入證 | [櫃買公告轉載](https://m.esunsec.com.tw/news/instant-detail.aspx?id=%7B5767DF0F-C158-416E-85C7-33856251D066%7D) |
| 8084 | 櫃買公告自 11/18 停止買賣。本輪未見 12/17 前恢復證據 | [櫃買 11/16 公告](https://dsp.tpex.org.tw/web/announcement/announcement_detail.php?content_file=MTE1MDIwMzE2ODEuaHRtbA%3D%3D&content_number=MTE1MDIwMzE2ODE%3D) |

Gate 5／W06 應在排除原因保留「交易限制／換發」類別。既有部位保留曝險，等待可成交或換股結算證據。上述回查沒有修改原資料。8084 的公告生效早於初查事件視窗，這類停止買賣狀態應核生效至恢復的有效區間。

### 事件來源涵蓋與換股時鐘

12/18 的已驗盤前 split taxonomy 是新一日證據。20 檔全數出現在當日獨立分母，亦均列為普通股且具資格欄 ISIN。6108／6141 為上市，6870／8084 為上櫃。20 檔在該 bundle 無 inactive overlay；這組欄位只證隔日具名商品身分，不能判定尚在換發或停買賣期間的股票已復牌。原 12/17 的四檔無列與十六檔零量維持分開，6108／6870 的一手公告待新增原件，停止重掃公告轉載。 [12/18 盤前 split bundle](../../output/formal_daily_publications/pit_taxonomy_preopen_split_v2/2026-12-18/bundle_manifest.json)

擴查四檔全部既有 canonical 事件，仍未找到 2026 年本次停買賣事件。發布 manifest 的年度完整性表示已查詢四種登錄端點的年度區間，無法證明涵蓋所有停牌原因與公司行動。櫃買 halt/resume 列最晚生效時間為台北 12/02 08:00，證交所減資結果列最晚生效日為台北 12/14，且減資結果屬 result-only。故不能從無列或年覆蓋旗標產生 `action_clear=true`。

- **6108** 的 11/10 轉載明列 12/10–17 停買賣、12/17 換股基準日、12/18 新股上市，每千舊股換 700 新股，每舊股退 3 元。8 月較早公告曾列十月時程，不能混用。仍待一手版本及實收證據。[11/10 完整轉載](https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=05adecf4-15d3-47cf-a0cf-a6d7bbb9092a)
- **6870** 的 12/10 轉載已列 12/17–25 停買賣、12/25 換股基準、12/28 新股上櫃及一舊股換四新股。仍待一手原件與換發結算。[12/10 完整轉載](https://m.esunsec.com.tw/news/instant-detail.aspx?id=%7B5767DF0F-C158-416E-85C7-33856251D066%7D)

兩輪定向查詢未取回這兩檔的交易所一手公告。待新原始版本或具名覆蓋證據出現時恢復查核。[事件發布 manifest](F:/Min/Python/Project/FA_Data/output/release_v4/official_market_events/runs/official-market-events-48390f5ed55a4d885be34ea6/manifest.json)

20 檔保留原始分母。16 檔標為原件零成交且當日價格缺失，四檔標為來源無列、交易資格未解。按決策或成交時鐘分開使用這些結論。12/17 收盤後行情只在證明於相應截止前可得時使用，不能回套盤前排名。禁止以報價、日後資料或零值替代缺失價格。進出場只認定契約允許的可成交證據，持倉保留未解曝險。此結果可進 Gate 5 比較的覆蓋與執行差異表，正式認列仍依 PIT、公司行動、交易限制及成交規格。
