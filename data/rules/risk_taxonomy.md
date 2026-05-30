# Risk Taxonomy — WorldSeller
*Classification system for cultural, platform, and compliance risks in cross-border e-commerce*
*Last updated: 2026-05-18*

---

## Risk Categories

### 1. FUNCTIONAL_CLAIM — 功效声明风险

**Definition:** Product claims about UV protection, cooling, or other functional properties that are unverifiable, exaggerated, or prohibited.

| Severity | Trigger | Example | Action |
|---|---|---|---|
| HIGH | Absolute UV claim | "blocks 100% of UV rays" | Replace with "UPF 50+ blocks 98% of UV radiation" |
| HIGH | Medical claim | "prevents skin cancer", "treats sun damage" | Remove; use "provides sun protection" |
| HIGH | Unverified UPF claim | "UPF 50+" with no test documentation | Add AATCC 183 test report reference |
| MEDIUM | Vague cooling claim | "cooling fabric" without specification | Add "contact-cooling ice silk" or specific fabric tech name |
| MEDIUM | Wash durability not stated | UV protection claim without wash durability | Add "UV protection maintained after X wash cycles" |
| LOW | Superlative without basis | "best UV cardigan" | Add qualifying context or remove |

**Market-specific notes:**
- Germany: strictest enforcement — Verbraucherzentrale monitors; legal action possible
- Japan: Amazon/Rakuten prohibit 最強/日本一 without verified third-party basis
- US: FTC guidelines apply; Amazon can suppress unverified health claims
- France: Code de la consommation applies to UV claims

---

### 2. CULTURAL — 文化风险

**Definition:** Content that conflicts with local cultural values, beauty standards, or social norms.

| Severity | Market | Trigger | Example | Action |
|---|---|---|---|---|
| HIGH | GCC/KSA | Immodest imagery | Bare arms, tight clothing in product photos | Use fully covered models or flat-lay |
| HIGH | GCC | Religious symbol misuse | Islamic symbols in branding | Remove; keep branding culturally neutral |
| HIGH | Japan | Anti-whitening messaging | "Get a tan", "sun-kissed glow" | Replace with 美白対策/白肌キープ framing |
| HIGH | GCC | Non-modest model styling | Western beach/swimwear context | Use GCC-appropriate outdoor settings |
| MEDIUM | Japan | Sporty/athletic aesthetic | Rash guard-style product photos for city use | Use きれいめ/office-appropriate styling |
| MEDIUM | France | Over-clinical cancer messaging | "Protect yourself from deadly UV rays" | Use aspirational lifestyle framing |
| MEDIUM | Germany | Unsubstantiated sustainability claim | "Eco-friendly" without certification | Add OEKO-TEX or recycled material documentation |
| MEDIUM | US | Anti-tan/whitening language | "Prevent tanning", "whitening protection" | Use health/outdoor framing instead |
| LOW | All | Non-localized lifestyle imagery | US beach photos for Japanese market | Use market-appropriate lifestyle scenes |

---

### 3. PLATFORM_COMPLIANCE — 平台合规风险

**Definition:** Violations of marketplace-specific rules that can result in listing suppression, account suspension, or legal action.

| Severity | Market | Rule | Consequence | Action |
|---|---|---|---|---|
| HIGH | Japan | No domestic administrator (2025-12+) | Listing blocked | Register Japan-based responsible party |
| HIGH | GCC | No UAE trade license | Cannot sell on Noon | Obtain UAE trade license before listing |
| HIGH | All | Main image not white background | Listing suppressed | Use pure white background (RGB 255,255,255) |
| HIGH | EU (FR/DE) | Missing fiber composition in local language | Regulatory violation | Add full composition in French/German |
| HIGH | Germany | Misleading UV claim | Legal action by Verbraucherzentrale | Substantiate all claims with test documentation |
| HIGH | All | Unauthorized certification logo | Trademark infringement | Only display logos with valid certificates |
| MEDIUM | Japan | Machine-translated copy | Ranking penalty | Use native Japanese copywriting |
| MEDIUM | Japan | No Japanese size chart | High return rate, negative reviews | Add S/M/L/LL + cm measurements |
| MEDIUM | GCC | No Arabic listing | Reduced KSA visibility | Add Arabic title and key features |
| MEDIUM | All | No size chart | High return rate | Add size chart image with measurements |
| LOW | Japan | Missing PPC campaign | Low organic visibility | Set up スポンサー広告 for new listings |

---

### 4. IMAGE — 图片风险

**Definition:** Product images that violate platform rules or cultural standards.

| Severity | Market | Trigger | Action |
|---|---|---|---|
| HIGH | GCC/KSA | Any bare skin visible on model | Use flat-lay or fully covered/hijab-wearing model |
| HIGH | All | Text/logo on main image | Remove all overlays from main image |
| HIGH | All | Headless mannequin | Use live model or flat-lay |
| MEDIUM | GCC | Non-modest lifestyle setting | Replace with GCC-appropriate outdoor scenes |
| MEDIUM | Japan | Tan/beach-glow model aesthetic | Use fair-skinned model in city/commute setting |
| MEDIUM | All | See-through fabric not disclosed | Test and state opacity; add "non-transparent fabric" |
| LOW | France | Sporty/technical product photography | Use elegant Parisian lifestyle setting |
| LOW | Germany | No infographic with specs | Add infographic showing UPF scale, certifications |

---

### 5. SIZING — 尺码风险

**Definition:** Sizing issues that lead to high return rates and negative reviews.

| Severity | Market | Issue | Action |
|---|---|---|---|
| HIGH | All | No size chart | Add size chart image with measurements in local units |
| HIGH | Japan | No Japanese sizing (S/M/L/LL) | Add Japanese standard sizing + cm measurements |
| HIGH | GCC | No cm measurements | Add measurements in cm; note "size up if between sizes" |
| HIGH | Germany | No German-language size guide | Add German size chart; Germany has 50% clothing return rate |
| MEDIUM | All | Asian sizing without warning | Add explicit note: "This product uses Asian sizing — size up 1-2 sizes" |
| MEDIUM | GCC | No plus sizes (3XL-4XL) | Consider offering larger sizes — undersupplied segment |
| LOW | US | No petite guidance | Add note for petite customers about length |

---

## Risk Severity Definitions

| Level | Definition | Response |
|---|---|---|
| **HIGH** | Can cause listing suppression, legal action, account suspension, or severe cultural offense | Must fix before publishing; blocks launch |
| **MEDIUM** | Causes negative reviews, reduced conversion, or cultural friction | Fix before launch; monitor closely |
| **LOW** | Minor optimization opportunity; unlikely to cause serious harm | Fix when possible; not launch-blocking |

---

## Evidence Requirements by Claim Type

| Claim | Required Evidence | Evidence Type |
|---|---|---|
| UPF 50+ | AATCC 183 or AS/NZS 4399 test report with reference number | platform_rule |
| UV Standard 801 | Hohenstein Institute certificate number | platform_rule |
| OEKO-TEX STANDARD 100 | Valid certificate number from oeko-tex.com | platform_rule |
| Skin Cancer Foundation seal | Official authorization from SCF | platform_rule |
| "Blocks 98% UV" | UPF 50+ test report (98% = UPF 50+) | knowledge_base |
| "Cooling / ice silk" | Fabric specification or contact-cooling test | knowledge_base |
| "Wash durability" | Number of wash cycles tested | knowledge_base |
| "Sustainable / recycled" | Material certification or supplier documentation | knowledge_base |
