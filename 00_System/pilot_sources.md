# Pilot Sources

Use this file to select the first pilot sources for testing the knowledge pipeline.

Pilot goal:

`01_Sources → 02_Paper_Notes → 03_Evidence_Claims → 05_Data_Records`

Do not process all sources at once. Start with 3 sources, revise schemas/templates, then expand to 20.

## Selection Criteria

- Prefer sources with clear experimental design, source metadata, and extractable findings.
- Include both Chinese and English sources if possible.
- Include at least one review/theory source for synthesis testing.
- Avoid sources with broken metadata until source sync is stable.

## Stage 1: First 3 Sources

| Slot | Category | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|---|
| P01 | acoustic_emission / uniaxial_compression | LiuBinDanZhouYaSuoJiPiLieShiYanXiaMeiDeShengFaSheTeZhengYanJiu2020 | [[刘斌 2020 - 单轴压缩及劈裂试验下煤的声发射特征研究]] | 中文实验文献；包含单轴压缩、巴西劈裂、声发射幅值/时空演化和破坏机制，适合测试 paper note 与后续 data record 抽取。 | selected |
| P02 | electromagnetic_radiation / electric_signal | PanYiShanBuTongJiaZaiSuLuXiaMeiYanDanZhouYaSuoDianHeGanYingGuiLuYanJiu2013 | [[潘一山 2013 - 不同加载速率下煤岩单轴压缩电荷感应规律研究]] | 中文实验文献；包含不同加载速率、煤岩单轴压缩、电荷感应、应力阈值，适合测试电信号类字段和不确定性表达。 | selected |
| P03 | review_or_theory / rockburst | heReviewRockburstExperiments2023 | [[He 2023 - A Review of Rockburst Experiments, Theories, and Simulations]] | 英文综述文献；覆盖 rockburst 实验、理论和模拟，适合测试综述型 paper note 与概念/方法层连接。 | selected |

## Stage 2: Full 20-Source Pilot

### Coal/Rock Uniaxial Compression + Acoustic Emission (10)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| AE01 |  |  |  | todo |
| AE02 |  |  |  | todo |
| AE03 |  |  |  | todo |
| AE04 |  |  |  | todo |
| AE05 |  |  |  | todo |
| AE06 |  |  |  | todo |
| AE07 |  |  |  | todo |
| AE08 |  |  |  | todo |
| AE09 |  |  |  | todo |
| AE10 |  |  |  | todo |

### Electromagnetic Radiation / Electric Potential / Resistivity (5)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| EMR01 |  |  |  | todo |
| EMR02 |  |  |  | todo |
| EMR03 |  |  |  | todo |
| EMR04 |  |  |  | todo |
| EMR05 |  |  |  | todo |

### Review / Theory / Rockburst / Failure Mechanism (5)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| RV01 |  |  |  | todo |
| RV02 |  |  |  | todo |
| RV03 |  |  |  | todo |
| RV04 |  |  |  | todo |
| RV05 |  |  |  | todo |

## Pilot Review Questions

- Does `paper_note.schema.yaml` capture the information we need?
- Are fields too sparse or too detailed?
- Does the template encourage unsupported summaries?
- Are `needs_check`, `unknown`, and `not_applicable` sufficient?
- Which taxonomy labels are missing?
- Should paper notes be one file per source or grouped by source bucket?
# Pilot Sources

Use this file to select the first pilot sources for testing the knowledge pipeline.

Pilot goal:

`01_Sources → 02_Paper_Notes → 03_Evidence_Claims → 05_Data_Records`

Do not process all sources at once. Start with 3 sources, revise schemas/templates, then expand to 20.

## Selection Criteria

- Prefer sources with clear experimental design, source metadata, and extractable findings.
- Include sources from different sub-topics if applicable to your domain.
- Include at least one review/theory source for synthesis testing.
- Avoid sources with broken metadata until source sync is stable.

## Stage 1: First 3 Sources

| Slot | Category | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|---|
| P01 | your_category | your_citation_key | [[Your Source Note]] | Reason for selecting this source | selected |
| P02 | your_category | your_citation_key | [[Your Source Note]] | Reason for selecting this source | selected |
| P03 | your_category | your_citation_key | [[Your Source Note]] | Reason for selecting this source | selected |

## Stage 2: Full 20-Source Pilot

### Your Topic Category A (10)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| A01 |  |  |  | todo |
| A02 |  |  |  | todo |
| ... |  |  |  | todo |
| A10 |  |  |  | todo |

### Your Topic Category B (5)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| B01 |  |  |  | todo |
| B02 |  |  |  | todo |
| B03 |  |  |  | todo |
| B04 |  |  |  | todo |
| B05 |  |  |  | todo |

### Your Topic Category C (5)

| Slot | Citation Key | Source Note | Reason | Status |
|---|---|---|---|---|
| C01 |  |  |  | todo |
| C02 |  |  |  | todo |
| C03 |  |  |  | todo |
| C04 |  |  |  | todo |
| C05 |  |  |  | todo |

## Pilot Review Questions

- Does your `paper_note.schema.yaml` capture the information you need?
- Are fields too sparse or too detailed?
- Does the template encourage unsupported summaries?
- Are `needs_check`, `unknown`, and `not_applicable` sufficient?
- Which taxonomy labels are missing?
- Should paper notes be one file per source or grouped by source bucket?
