# Accessibility notes

This document records the key text and focus colors used by the frontend after the Phase 7.3.2 contrast updates. Contrast ratios are calculated using the WCAG relative-luminance formula and rounded to two decimal places.

| Purpose | Foreground | Background | Contrast |
| --- | --- | --- | ---: |
| Secondary text on cards | `#56635b` | `#ffffff` | 6.30:1 |
| Secondary text on workspace | `#56635b` | `#f4f6f5` | 5.81:1 |
| Default focus outline on light surfaces | `#286044` | `#ffffff` | 7.38:1 |
| Focus outline on sidebar | `#a9d7b5` | `#202320` | 9.88:1 |
| Warning text | `#694214` | `#fff4e4` | 8.08:1 |
| Error text | `#8b443a` | `#fbefed` | 6.25:1 |

These source-level checks do not establish full WCAG conformance. Monaco's actual accessibility tree, keyboard behavior with assistive technology, color contrast in every component state, and responsive behavior still need manual browser and screen-reader checks. The Monaco editor test double verifies that the accessible editor option is supplied; it does not represent the real editor DOM.
