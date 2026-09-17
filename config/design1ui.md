# FIOS Design 1 UI --- Recreation Specification

## 0. Design Intent

FIOS should look like a **premium financial intelligence terminal**, not
a retail trading dashboard or generic SaaS analytics product.

**Core visual statement**

> Calm, institutional, data-dense, editorial, and opinionated.

The interface should answer four questions in order:

1.  **What is happening?**
2.  **Why is it happening?**
3.  **How confident is FIOS?**
4.  **What would invalidate the view?**

\[Certain\] The reference design uses a dark graphite interface,
restrained accent colors, strong information hierarchy, compact
analytical panels, and a research-terminal composition.

\[Likely\] The strongest differentiation comes from the hierarchy of
information rather than decorative effects.

------------------------------------------------------------------------

# 1. Global Layout

## 1.1 Canvas

-   Desktop-first financial terminal.
-   Recommended design viewport: 1440--1600 px wide.
-   Reference composition is approximately 1536 × 1024.
-   Full-height application shell.
-   Fixed left navigation.
-   Main content scrolls independently.
-   Main content should not be visually centered like a marketing
    website; it should feel like an operating workspace.

### Recommended proportions

``` text
┌────────────┬──────────────────────────────────────────────┐
│            │ Header / Search                              │
│  Sidebar   ├──────────────────────────────────────────────┤
│  ~116 px   │ Market ticker strip                          │
│            ├──────────────────────────────────────────────┤
│            │ Main analytical workspace                    │
│            │                                              │
│            │                                              │
│            └──────────────────────────────────────────────┘
└────────────┴──────────────────────────────────────────────┘
```

\[Likely\] Sidebar width should remain visually narrow so the financial
content dominates.

------------------------------------------------------------------------

# 2. Color System

## 2.1 Base Colors

Use a near-black graphite palette rather than pure black.

``` css
--bg-root:        #070D14;
--bg-sidebar:     #09111A;
--bg-panel:       #0D151F;
--bg-panel-2:     #101923;
--bg-hover:       #141F2B;

--border:         rgba(255,255,255,0.08);
--border-strong:  rgba(255,255,255,0.12);

--text-primary:   #E7E9EC;
--text-secondary: #929BA7;
--text-muted:     #626C78;
```

Do not use bright white for normal text.

Use hierarchy:

``` text
Primary      #E7E9EC
Secondary    #929BA7
Muted        #626C78
```

## 2.2 Semantic Colors

``` css
--positive: #2FD071;
--negative: #FF4D4D;
--warning:  #F2B84B;
--accent:   #E7B83F;
--info:     #42B8E8;
```

Rules:

-   Green = positive / improving / net buying.
-   Red = negative / deterioration / net selling.
-   Amber/gold = FIOS intelligence, important levels, selected state.
-   Cyan = informational or secondary analytical state.
-   Purple should be avoided as a major brand color.
-   Never use all semantic colors simultaneously inside one small
    component.

\[Certain\] The reference design relies on restrained green/red usage
and gold as the principal identity accent.

------------------------------------------------------------------------

# 3. Typography

## 3.1 Recommended Font Stack

Primary:

``` css
font-family:
  "Inter",
  "Geist",
  -apple-system,
  BlinkMacSystemFont,
  sans-serif;
```

Numerical / terminal values:

``` css
font-family:
  "IBM Plex Mono",
  "JetBrains Mono",
  monospace;
```

\[Likely\] A monospace numerical font improves the terminal character of
prices, percentages, flows, and levels.

## 3.2 Type Hierarchy

``` text
Page / Asset title     28–34 px / 600
Large price            30–36 px / 600
Section title          12–14 px / 600
Body                    13–14 px / 400
Secondary data          11–12 px / 400
Micro labels             9–11 px / 500
```

Avoid oversized marketing-style headings.

------------------------------------------------------------------------

# 4. Navigation Sidebar

## Visible Items

Reference design shows:

``` text
FIOS
FINANCIAL
INTELLIGENCE
OPERATING
SYSTEM

Overview
Markets
Ideas
Screener
Portfolio
Research
Calendar
Terminal
```

Bottom:

``` text
Dark / Theme toggle
Need help?
Contact us
```

## Sidebar Rules

-   Fixed vertical position.
-   Very dark background, slightly different from main canvas.
-   Logo is text-based and restrained.
-   Active navigation uses a thin gold vertical indicator.
-   Active icon/text can use warm gold or off-white.
-   Inactive icons are muted gray.
-   Do not use colorful icons.
-   Icons should be outline-based and visually consistent.
-   Navigation labels should remain short.

### Active item

``` text
│  ◉ Overview
```

The gold line is more important than a large filled navigation pill.

------------------------------------------------------------------------

# 5. Top Header / Global Search

The reference design uses a compact search field:

``` text
⌕  Search ticker, company or keyword...                 ⌘ K
```

Right side:

``` text
Notification
User initials
Dropdown
```

## Rules

-   Search is a global command surface.
-   Keyboard shortcut should be visible.
-   Search field should be dark with a subtle border.
-   Do not make it visually dominant.
-   Search should accept:
    -   ticker
    -   company
    -   sector
    -   research topic
    -   FIOS concept
    -   command

\[Likely\] `⌘K` / `Ctrl+K` reinforces the terminal identity.

------------------------------------------------------------------------

# 6. Market Ticker Strip

Directly beneath the header:

``` text
IHSG
6,373.85
+0.42%

USD/IDR
16,482
+0.18%

XAU/USD
3,318.2
-0.31%

Foreign Flow (IDX)
+184B
Net Buy
```

Each instrument has a tiny sparkline.

## Rules

-   Horizontal strip.
-   4--6 instruments maximum.
-   Each instrument gets:
    -   label
    -   value
    -   daily change
    -   optional micro-chart
-   Avoid giant KPI cards.
-   Sparkline should be subtle.
-   Green/red should indicate direction only.
-   Foreign Flow can use positive green + small `Net Buy` label.

------------------------------------------------------------------------

# 7. Asset Header Card

## Content

For ASSA:

``` text
Markets > IDX Equities > ASSA

ASSA
ASSA Logistics Tbk.
IDX: ASSA

Industrials
Transportation & Logistics

Rp 620
+5 (+0.81%)
26 Aug 2026 15:14 WIB

☆ Add to Watchlist
```

## Layout

Left:

``` text
Ticker
Company
Exchange
Sector
Industry
```

Right:

``` text
Price
Daily change
Timestamp
Watchlist
```

## Rules

-   Asset name is the primary anchor.
-   Price is large.
-   Sector/industry appears as muted chips.
-   Watchlist is secondary.
-   Timestamp is small.
-   Do not put the ticker search form inside this section.
-   Asset header should feel like an equity research page, not a form.

------------------------------------------------------------------------

# 8. FIOS View / Investment Thesis Panel

This is the most important card.

## Content

``` text
FIOS VIEW

ACCUMULATION
Early Markup Phase

Confidence
74%

Smart money is accumulating.
Price has reclaimed key levels,
but markup confirmation is
still required.
```

Adjacent analytical fields:

``` text
Trend        ↑  Uptrend
Momentum     ↑  Improving
Volume       —  Normal
Volatility   —  Normal
```

Key levels:

``` text
Support       590
Pivot         625
Resistance    659
Invalidation  < 590
```

## Rules

-   This panel must appear before deep technical data.
-   It answers `What does FIOS think?`
-   The primary state should use the FIOS gold accent.
-   Confidence should be visually obvious.
-   Use a ring / circular progress indicator for confidence.
-   Keep thesis text to 2--4 lines.
-   Never expose raw model output here.
-   Use investor language rather than indicator jargon.
-   Invalidation must always be visible when a directional thesis
    exists.

### Example states

``` text
ACCUMULATION
MARKUP
BREAKOUT WATCH
TREND CONTINUATION
DISTRIBUTION
MARKDOWN
NEUTRAL
```

\[Certain\] The reference design clearly prioritizes a thesis,
confidence, trend, momentum, volume, volatility, and key price levels
before the detailed chart.

------------------------------------------------------------------------

# 9. Main Price Chart

## Controls

Top-left:

``` text
1D  1W  1M  3M  6M  YTD  1Y  3Y  5Y
```

Selected:

``` text
6M
```

Top-right:

``` text
Technical ▾
Fullscreen
```

Indicator row:

``` text
EMA 21/50
BB (20,2)
BB (20,2)
Volume
```

Chart body:

-   Candlestick chart.
-   Price scale on right.
-   Time scale on bottom.
-   EMA overlays.
-   Bollinger Bands.
-   Volume below price.
-   RSI panel at bottom.
-   Important horizontal levels.
-   Current pivot / support / resistance labels.

## Rules

-   Chart must be visually subordinate to the FIOS thesis.
-   Avoid excessive gridlines.
-   Use subtle grid opacity.
-   Candles should be compact.
-   Do not use giant indicator labels.
-   Important levels may use gold.
-   Support/resistance labels should remain legible but small.
-   Volume uses muted positive/negative colors.
-   RSI should be visually quieter than price.
-   Technical complexity can be hidden behind `Technical ▾`.

\[Certain\] The reference uses a 6M timeframe, candlesticks, EMA,
Bollinger Bands, volume, and RSI.

------------------------------------------------------------------------

# 10. FIOS Signal Card

Placed immediately to the right of the main chart.

## Content

``` text
FIOS SIGNAL

Price Structure      → Neutral
Money Flow            ↑ Positive
Momentum              ↑ Positive
Volume                — Normal
Volatility             — Normal

────────────────────

Overall
Positive

Confidence
74%

Risk Level
Medium
```

## Rules

-   This is an interpretation panel, not a second chart.
-   One row = one signal.
-   Use directional arrows.
-   Use text + direction, not color alone.
-   Overall verdict gets larger typography.
-   Confidence is large.
-   Risk is amber when medium.
-   Keep card compact.

------------------------------------------------------------------------

# 11. Broker Flow & Bandarmologi Section

## Header

``` text
BROKER FLOW & BANDARMOLOGI

Flow Score: 15/100
Avg Bandar: Rp 625 (+0.12%)
CR3: 59.3%  High Concentration
```

## Three-column structure

### A. Broker Participation

``` text
Broker Participation

[Donut]

Foreign      47.0%
Domestic     49.7%
Retail        3.3%
```

Rules:

-   Donut should be small.
-   Percentage legend below.
-   Foreign / Domestic / Retail use controlled semantic colors.
-   Do not use a giant chart.

### B. Top 5 Net Buyers

``` text
TOP 5 NET BUYERS

Stockbit Sekuritas Digital       +Rp 1.27B
Panin Sekuritas Tbk               +Rp 0.76B
Panca Global Sekuritas            +Rp 0.32B
Investindo Nusantara Sekuritas   +Rp 0.32B
Sinarmas Sekuritas                +Rp 0.32B
```

Rules:

-   Broker initials can be displayed in small square badges.
-   Amount is right aligned.
-   Positive amount is green.
-   Avoid excessive rows.
-   Maximum 5 in the default view.

### C. Top 5 Net Sellers

``` text
TOP 5 NET SELLERS

UBS Sekuritas Indonesia            -Rp 1.75B
KB Valbury Sekuritas               -Rp 0.73B
Ekopital Sekuritas                 -Rp 0.61B
Korea Investment and Securities    -Rp 0.50B
Maybank Sekuritas Indonesia        -Rp 0.45B
```

Rules:

-   Same structure as buyers.
-   Negative amounts are red.
-   Keep alignment identical to buyer table.

------------------------------------------------------------------------

# 12. FIOS Analysis Section

This section converts data into an investment narrative.

## Recommended four columns

### Key Takeaway

``` text
ASSA menunjukkan akumulasi oleh broker besar
dengan flow asing yang positif. Harga berada
di atas EMA50 dan mendekati resistance kuat.

Konfirmasi breakout di atas Rp660 akan
menguatkan fase markup.
```

### Bull Case

``` text
• Foreign flow net buy
• Broker accumulation increasing
• Price above key moving averages
• Sector sentiment improving
```

### Risk / Invalidation

``` text
• Breakdown below Rp590
• Foreign flow reversal
• High concentration
• Weak market breadth
```

### Potential Scenario

``` text
Bullish     660 – 690
Neutral     590 – 660
Bearish     550 – 590
```

## Rules

-   This section must use prose + evidence.
-   Avoid raw indicator dumps.
-   Bull and Risk columns should use subtle semantic accents.
-   Scenario values should be clearly separated.
-   The invalidation column is more important than the bullish
    prediction.
-   Never present a target as certainty.

\[Likely\] This is the section that most directly upgrades FIOS from a
charting product into an investment intelligence product.

------------------------------------------------------------------------

# 13. Related Ideas

Reference layout:

``` text
RELATED IDEAS

JSMR
CONSTRUCTIVE
Confidence 72%

BIRD
BREAKOUT WATCH
Confidence 67%

GOTO
NEUTRAL
Confidence 58%

View all ideas →
```

## Rules

-   Maximum 3--4 related assets.
-   Each mini-card contains:
    -   ticker
    -   FIOS state
    -   confidence
    -   tiny sparkline
-   Do not show full technical metrics.
-   Use this area for discovery, not analysis.
-   The user should be able to click into the full asset page.

------------------------------------------------------------------------

# 14. FIOS Assistant

The assistant should be contextual, not a generic chatbot.

Reference:

``` text
FIOS ASSISTANT

Ask anything about ASSA...
```

Suggested quick actions:

``` text
Summary
Risk
Comparables
News
```

## Rules

Do not expose raw model output such as:

``` text
[AGOR] Rp14 (-0.67%) | Pos 60D...
```

Instead:

``` text
Why is ASSA rated Accumulation?
What invalidates the thesis?
Compare ASSA vs JSMR
What changed in foreign flow?
```

The assistant should inherit the current context:

``` text
Current asset = ASSA
Current timeframe = 6M
Current FIOS view = Accumulation
Current confidence = 74%
```

\[Certain\] Contextual AI is more coherent with this terminal design
than a standalone chatbot panel.

------------------------------------------------------------------------

# 15. Footer / Disclaimer

Use a small muted footer:

``` text
Disclaimer: Data is provided for informational purposes only.
FIOS is not a registered investment advisor.

FIOS © 2026
```

Rules:

-   Very small.
-   Muted.
-   Never compete visually with financial information.

------------------------------------------------------------------------

# 16. Card Design System

Do not treat every component as a floating rounded card.

## Primary Panel

``` css
background: #0D151F;
border: 1px solid rgba(255,255,255,.08);
border-radius: 8px;
```

## Secondary Panel

``` css
background: transparent;
border-top: 1px solid rgba(255,255,255,.08);
```

## Mini Card

``` css
background: #101923;
border: 1px solid rgba(255,255,255,.07);
border-radius: 6px;
```

## Rules

-   Primary cards: 6--8 px radius.
-   Avoid 16--24 px SaaS-style corners.
-   Avoid heavy shadows.
-   Avoid glassmorphism.
-   Avoid gradients except extremely subtle background treatment.
-   Use dividers to separate information.
-   Prefer flat surfaces.

------------------------------------------------------------------------

# 17. Spacing System

Use an 8-point base grid.

``` text
4px   micro gap
8px   compact gap
12px  label/value gap
16px  component gap
24px  section gap
32px  major section gap
```

Recommended:

``` css
--space-1: 4px;
--space-2: 8px;
--space-3: 12px;
--space-4: 16px;
--space-5: 24px;
--space-6: 32px;
```

Rules:

-   Inside compact tables: 8--12 px.
-   Between cards: 12--16 px.
-   Between major sections: 20--32 px.
-   Do not create large empty marketing-style spaces.

------------------------------------------------------------------------

# 18. Border and Elevation Rules

Use borders instead of shadows.

Preferred:

``` css
border: 1px solid rgba(255,255,255,0.08);
```

Hover:

``` css
border-color: rgba(242,184,75,0.30);
```

Selected:

``` css
border-color: rgba(242,184,75,0.55);
```

Avoid:

``` css
box-shadow: 0 20px 60px rgba(...);
```

The interface should feel like a precision instrument, not a floating
card gallery.

------------------------------------------------------------------------

# 19. Badge Rules

Badges are semantic, not decorative.

### Positive

``` text
CONSTRUCTIVE
NET BUY
POSITIVE
UPTREND
```

### Warning

``` text
WATCH
MEDIUM RISK
HIGH CONCENTRATION
BREAKOUT WATCH
```

### Negative

``` text
DISTRIBUTION
NET SELL
BEARISH
INVALIDATED
```

Rules:

-   Short labels.
-   Uppercase or small caps.
-   Small font.
-   Low saturation.
-   Do not use badges for every data point.

------------------------------------------------------------------------

# 20. Information Hierarchy

The page must follow this priority:

``` text
LEVEL 1
What FIOS thinks
        ↓
LEVEL 2
Why FIOS thinks it
        ↓
LEVEL 3
Price / flow / technical evidence
        ↓
LEVEL 4
Risk and invalidation
        ↓
LEVEL 5
Raw/deep data
```

Never reverse this order.

\[Certain\] The current interface's main weakness is that it presents
technical/raw data before the conclusion. The redesign should invert
that hierarchy.

------------------------------------------------------------------------

# 21. Data Presentation Rules

## Prefer

``` text
Money Flow        ↑ Positive
Trend             ↑ Uptrend
Volatility        — Normal
Confidence        74%
```

## Avoid

``` text
Money Flow = 0.684829
TrendScore = 72.381
VolatilityFactor = 0.9821
```

Raw numerical precision should only appear in a detailed view.

------------------------------------------------------------------------

# 22. FIOS State Machine

The UI should have a finite set of investment states.

``` text
NEUTRAL
    ↓
ACCUMULATION
    ↓
EARLY MARKUP
    ↓
MARKUP
    ↓
BREAKOUT
    ↓
DISTRIBUTION
    ↓
MARKDOWN
```

Possible state modifiers:

``` text
EARLY
CONFIRMED
WEAKENING
FAILED
```

Example:

``` text
ACCUMULATION · EARLY
MARKUP · CONFIRMED
BREAKOUT · WATCH
DISTRIBUTION · EARLY
```

\[Likely\] A constrained state vocabulary will make FIOS feel like a
proprietary analytical framework instead of a collection of indicators.

------------------------------------------------------------------------

# 23. Confidence Rules

Confidence must never be presented as certainty.

Example:

``` text
Confidence 74%
```

Interpretation:

``` text
70–79  High
60–69  Moderate
50–59  Low
<50    Unclear
```

Use the confidence number as a synthesis of evidence, not a probability
of future return.

Do not write:

> "74% chance stock will rise."

Write:

> "FIOS confidence in the current setup: 74%."

\[Certain\] This distinction is necessary to avoid visually implying
probabilistic certainty where the underlying model may not support it.

------------------------------------------------------------------------

# 24. Responsive Rules

At desktop width:

``` text
Sidebar
+
Main content
```

At tablet:

``` text
Collapsed sidebar
Main content
```

At mobile:

``` text
Top header
Asset summary
FIOS view
Chart
Signals
Flow
Analysis
```

Three-column broker flow becomes:

``` text
Broker Participation
Top Buyers
Top Sellers
```

stacked vertically.

------------------------------------------------------------------------

# 25. Interaction Rules

## Hover

Hover should reveal:

-   additional context
-   exact value
-   timestamp
-   source
-   methodology where appropriate

Do not use dramatic animations.

## Click

Clicking:

``` text
Confidence
```

opens:

``` text
Confidence Breakdown
```

Clicking:

``` text
Money Flow
```

opens:

``` text
Broker Flow Detail
```

Clicking:

``` text
Invalidation
```

opens:

``` text
What would change the thesis?
```

## Animation

Use subtle transitions:

``` css
transition: 120–180ms ease;
```

Avoid:

-   bouncing
-   large slide animations
-   glowing cards
-   animated gradients
-   excessive chart motion

------------------------------------------------------------------------

# 26. What NOT to Recreate

Do not reproduce the weaknesses of the old FIOS interface.

### Avoid

1.  Too many independent rounded cards.
2.  Rainbow color palettes.
3.  Raw AI text dumps.
4.  Technical indicators competing with the thesis.
5.  Giant KPI tiles.
6.  Excessive shadows.
7.  Excessive pill-shaped UI.
8.  Bright neon green/red.
9.  Unnecessary gradients.
10. Every metric having its own icon.
11. Long lists before conclusions.
12. Making the user infer the investment thesis.

------------------------------------------------------------------------

# 27. Design Personality

The intended personality is:

``` text
Mature
Institutional
Calm
Analytical
Precise
Confident
Understated
Data-driven
```

Not:

``` text
Retail trading app
Crypto terminal
Gaming dashboard
AI chatbot
Fintech startup landing page
```

------------------------------------------------------------------------

# 28. Core Design Rule

Every component should pass this test:

> **Does this help the investor understand the market faster?**

If yes, keep it.

If it only makes the interface look sophisticated, remove it.

The visual target is not "more beautiful".

The target is:

> **More credible + easier to interpret + faster to make a decision.**

------------------------------------------------------------------------

# 29. Reference Page Architecture

Final page hierarchy:

``` text
FIOS
│
├── Global Header
│   └── Search / Command / User
│
├── Market Strip
│   ├── IHSG
│   ├── USD/IDR
│   ├── XAU/USD
│   └── Foreign Flow
│
├── Asset Header
│   └── ASSA / Price / Sector / Watchlist
│
├── FIOS View
│   ├── Thesis
│   ├── Confidence
│   ├── Trend
│   ├── Momentum
│   ├── Volume
│   ├── Volatility
│   └── Key Levels
│
├── Market Structure
│   ├── Price Chart
│   └── FIOS Signal
│
├── Capital Flow
│   ├── Participation
│   ├── Top Buyers
│   └── Top Sellers
│
├── FIOS Analysis
│   ├── Key Takeaway
│   ├── Bull Case
│   ├── Risk / Invalidation
│   └── Scenarios
│
├── Related Ideas
│
├── Contextual FIOS Assistant
│
└── Disclaimer
```

------------------------------------------------------------------------

# 30. Final Recreation Checklist

-   [ ] Dark graphite base
-   [ ] Narrow fixed sidebar
-   [ ] FIOS gold identity accent
-   [ ] Minimal semantic colors
-   [ ] Strong asset header
-   [ ] FIOS View above technical data
-   [ ] Thesis visible immediately
-   [ ] Confidence visible
-   [ ] Invalidation visible
-   [ ] Main chart + signal panel
-   [ ] Capital flow section
-   [ ] Buyer/seller tables
-   [ ] FIOS Analysis section
-   [ ] Bull case
-   [ ] Risk / invalidation
-   [ ] Scenario ranges
-   [ ] Related Ideas
-   [ ] Contextual AI assistant
-   [ ] Minimal footer
-   [ ] No raw AI output
-   [ ] No excessive card nesting
-   [ ] No neon colors
-   [ ] No excessive rounded corners
-   [ ] No heavy shadows
-   [ ] No decorative gradients
-   [ ] No indicator overload
-   [ ] Progressive disclosure for deep technical data

------------------------------------------------------------------------

# 31. Non-Negotiable UX Principle

**FIOS must lead with interpretation and support it with evidence.**

The user should be able to understand the entire investment setup
without opening the chart:

``` text
ASSA
↓
ACCUMULATION
↓
74% CONFIDENCE
↓
Why?
Foreign flow + broker accumulation
↓
What confirms?
Breakout > 660
↓
What invalidates?
< 590
↓
Deep dive
Chart / broker / technical / research
```

That sequence is the core of Design 1.
