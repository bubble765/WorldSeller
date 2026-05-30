import { AnalysisWorkbench } from "../../components/AnalysisWorkbench";

export default function UploadPage() {
  return (
    <main className="page analysis-shell">
      <section className="analysis-header editorial-analysis-header">
        <div className="analysis-header-copy">
          <p className="eyebrow">分析入口</p>
          <h1 className="display-title">让五国智能体开始工作</h1>
          <p className="muted">
            只需要商品标题和商品描述，就可以启动一轮新的分析。可选信息与图片会增强判断质量，但不是必填项。
          </p>
        </div>
        <div className="analysis-header-meta">
          <span className="keyword-pill">五国智能体</span>
          <span className="keyword-pill">持久化经验</span>
          <span className="keyword-pill">本地化方案</span>
          <span className="keyword-pill">风险审查</span>
          <span className="keyword-pill">国家辩论</span>
        </div>
      </section>
      <AnalysisWorkbench />
    </main>
  );
}
