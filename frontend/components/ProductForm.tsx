"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { API_BASE } from "../lib/api";

const DEMO_PRODUCT = {
  title: "女士轻薄防晒开衫",
  description: "适合夏季通勤与户外使用的轻薄防晒开衫，面料透气，穿着舒适，兼顾基础防护与日常搭配。",
  materials: "88% 聚酯纤维，12% 氨纶",
  certifications: "UPF 50+",
  platform: "亚马逊",
  target_markets: "",
  image_description: "中性色长袖轻薄防晒开衫，适合通勤和户外场景，整体风格简洁。",
  price_usd: "29.9"
};

type ProductFormProps = {
  onCreatedRun?: (runId: string) => void;
};

export function ProductForm({ onCreatedRun }: ProductFormProps) {
  const router = useRouter();
  const [form, setForm] = useState({
    title: "",
    description: "",
    materials: "",
    certifications: "",
    platform: "",
    target_markets: "",
    image_description: "",
    price_usd: "",
  });
  const [images, setImages] = useState<File[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  function updateImages(nextFiles: FileList | File[]) {
    const normalized = Array.from(nextFiles).filter((file) => file.type.startsWith("image/")).slice(0, 3);
    setImages(normalized);
    if (!normalized.length) {
      setError("请选择 JPG、PNG、WebP 等图片文件。");
      return;
    }
    setError("");
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const imageInputs = await Promise.all(images.slice(0, 3).map(fileToImageInput));
      const title = form.title.trim();
      const description = form.description.trim();
      const materials = splitCsv(form.materials);
      const targetMarkets = splitCsv(form.target_markets).map(normalizeMarketName);

      if (!title) {
        throw new Error("请先填写商品标题。");
      }

      if (!description) {
        throw new Error("请先填写商品描述。");
      }

      const response = await fetch(`${API_BASE}/api/v1/workflows/runs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enable_debate: true,
          product_input: {
            title,
            description,
            materials,
            certifications: splitCsv(form.certifications),
            platform: form.platform,
            target_markets: targetMarkets,
            image_description: form.image_description,
            image_inputs: imageInputs,
            price_usd: form.price_usd.trim() ? Number(form.price_usd) : null
          }
        })
      });
      if (!response.ok) {
        let detail = "";
        try {
          const errorPayload = await response.json();
          detail = typeof errorPayload?.detail === "string" ? errorPayload.detail : "";
        } catch {
          detail = "";
        }
        throw new Error(detail || `Request failed: ${response.status}`);
      }
      const payload = await response.json();
      if (onCreatedRun) {
        onCreatedRun(payload.run_id);
      } else {
        router.push(`/workflow/${payload.run_id}`);
      }
    } catch (submissionError) {
      setError(submissionError instanceof Error ? submissionError.message : "Unknown error");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="stack analysis-form" onSubmit={onSubmit}>
      <section className="form-section">
        <div className="form-section-header">
          <div>
            <p className="eyebrow">核心输入</p>
            <h2 className="form-section-title">数据输入</h2>
          </div>
          <span className="badge complete">必填 2 项</span>
        </div>
        <p className="form-section-note">
          只需要商品标题和商品描述就能开始，其他字段全部都是可选项。你也可以上传最多 3 张图片。
        </p>
        <div className="form-grid">
          <label className="field full">
            <span>商品标题</span>
            <input
              placeholder="例如：防晒透气开衫"
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
            />
          </label>
          <label className="field full">
            <span>商品描述</span>
            <textarea
              rows={4}
              placeholder="用中文直接描述商品材质、功能、使用场景和目标人群即可。"
              value={form.description}
              onChange={(event) => setForm({ ...form, description: event.target.value })}
            />
          </label>
        </div>
      </section>

      <section className="form-section">
        <div className="form-section-header">
          <div>
            <p className="eyebrow">增强信息</p>
            <h3 className="form-section-title" style={{ fontSize: 24 }}>可选信息</h3>
          </div>
          <span className="badge idle">可选</span>
        </div>
        <div className="form-grid">
          <label className="field">
            <span>材质</span>
            <input
              placeholder="例如：棉，聚酯纤维"
              value={form.materials}
              onChange={(event) => setForm({ ...form, materials: event.target.value })}
            />
          </label>
          <label className="field">
            <span>认证</span>
            <input
              placeholder="例如：CE，FCC，UPF 50+"
              value={form.certifications}
              onChange={(event) => setForm({ ...form, certifications: event.target.value })}
            />
          </label>
          <label className="field">
            <span>平台</span>
            <input
              placeholder="例如：亚马逊、TikTok Shop、独立站"
              value={form.platform}
              onChange={(event) => setForm({ ...form, platform: event.target.value })}
            />
          </label>
          <label className="field">
            <span>目标国家</span>
            <input
              placeholder="可留空；如填写可用中文，例如：美国，日本，德国"
              value={form.target_markets}
              onChange={(event) => setForm({ ...form, target_markets: event.target.value })}
            />
          </label>
          <label className="field">
            <span>参考售价 USD</span>
            <input
              placeholder="例如：29.9"
              value={form.price_usd}
              onChange={(event) => setForm({ ...form, price_usd: event.target.value })}
            />
          </label>
          <label className="field full">
            <span>图片描述</span>
            <textarea
              rows={3}
              placeholder="如果不上传图片，可以用中文描述主图构图、颜色、使用场景。"
              value={form.image_description}
              onChange={(event) => setForm({ ...form, image_description: event.target.value })}
            />
          </label>
        </div>
      </section>

      <section className="form-section">
        <div className="form-section-header">
          <div>
            <p className="eyebrow">图片输入</p>
            <h3 className="form-section-title" style={{ fontSize: 24 }}>上传图片</h3>
          </div>
          <span className="badge running">{images.length}/3 张</span>
        </div>
        <div
          className="drop-zone"
          data-active={dragActive ? "true" : "false"}
          onDragOver={(event) => {
            event.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={(event) => {
            event.preventDefault();
            setDragActive(false);
          }}
          onDrop={(event) => {
            event.preventDefault();
            setDragActive(false);
            updateImages(event.dataTransfer.files);
          }}
        >
          <div className="drop-zone-copy">
            <strong>点击或拖拽图片到这里</strong>
            <p>支持 JPG / PNG，最多 3 张。图片支持可选，不上传也可以直接分析。</p>
            <p className="drop-zone-action">点击选择图片</p>
          </div>
          <input
            className="drop-zone-input"
            type="file"
            accept="image/*"
            multiple
            onChange={(event) => {
              updateImages(event.target.files || []);
              event.target.value = "";
            }}
          />
        </div>
        {images.length ? (
          <div className="pill-row">
            {images.map((file) => (
              <span className="keyword-pill" key={`${file.name}-${file.size}`}>{file.name}</span>
            ))}
          </div>
        ) : null}
      </section>

      {error ? <p className="muted" style={{ color: "var(--alert)" }}>{error}</p> : null}
      <div className="actions analysis-form-actions">
        <button className="btn" type="submit" disabled={submitting}>
          {submitting ? "提交中..." : "开始分析"}
        </button>
        <button
          className="btn secondary"
          type="button"
          onClick={() => {
            setForm(DEMO_PRODUCT);
            setImages([]);
          }}
        >
          载入示例
        </button>
      </div>
    </form>
  );
}

function splitCsv(value: string): string[] {
  return value
    .split(/[,，;；、]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function normalizeMarketName(value: string): string {
  const key = value.trim().toLowerCase();
  const map: Record<string, string> = {
    "美国": "US",
    "us": "US",
    "usa": "US",
    "日本": "Japan",
    "japan": "Japan",
    "jp": "Japan",
    "德国": "Germany",
    "germany": "Germany",
    "de": "Germany",
    "英国": "UK",
    "uk": "UK",
    "united kingdom": "UK",
    "法国": "France",
    "france": "France",
    "意大利": "Italy",
    "italy": "Italy",
    "西班牙": "Spain",
    "spain": "Spain",
    "欧洲": "Europe",
    "europe": "Europe",
    "中东": "Middle East",
    "middle east": "Middle East",
    "阿联酋": "UAE",
    "uae": "UAE",
    "沙特": "Saudi Arabia",
    "saudi arabia": "Saudi Arabia",
  };
  return map[key] || value.trim();
}

function fileToImageInput(file: File): Promise<{ filename: string; media_type: string; data_url: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      resolve({
        filename: file.name,
        media_type: file.type || "image/jpeg",
        data_url: typeof reader.result === "string" ? reader.result : "",
      });
    };
    reader.onerror = () => reject(reader.error || new Error("Failed to read image file"));
    reader.readAsDataURL(file);
  });
}
