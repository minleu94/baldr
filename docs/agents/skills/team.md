# Team 任務工作流

多階段、跨角色或需交接時使用。Root 依[路由](../skills_registry.md)負責全程，遵守[共同規範](../shared_context.md)。

1. **接案**　確認成果、範圍、驗收方式、已有變更及資料／Git 限制。以 `document_control.py route` 判定角色，依[持久化條件](../shared_state/README.md)建立任務。獨立委派須明確授權，依[協作規範](../multi_agent_workflow.md)記錄分工及實際回報。
2. **影響**　依[產品變更流程](../../00_core/PRODUCT_CHANGE_WORKFLOW.md)核對契約、依賴、Feature Map、文件與測試。列預期行為、環境、資源、隔離和通過條件，先完成適用的架構、資料或清理複核。
3. **執行**　在授權範圍內完成實作、必要修復、QA 及文件同步。以本次實際差異重跑分類，補核未知影響。重型 QA 由 root 序列執行，失敗保留原始收據。
4. **驗收**　依[QA 分流](../testing_qa_agent.md)複核必要檢查。每個 `route.gates` 項須有唯一 `passed` 及證據。條件式驗證不適用才可附理由記 `not_applicable`。建議另列。失敗、未跑、缺證據或有剩餘工作不得標 done。Root 核對收據內容、版本與範圍。
5. **交付**　依風險摘要範圍、角色、檔案、測試計畫與結果、文件、Git 狀態和限制。需暫停時更新本任務的已讀／已改檔、阻塞與安全接手點。整合不授權推送、發布或清理。

有任務基準時，交付前執行 [health](../../00_core/PRODUCT_CHANGE_WORKFLOW.md#治理健康檢查)。逐項判讀範圍外差異、金融候選與未核項。不得自動認領、清理或提交其他工作的修改。
