# Changelog

## v1.2.0

- Introduced a versioned local SVG theme format and four bundled themes: Infinitum, Midnight, Terminal and Monochrome.
- Customize light/dark colors, SVG templates, calendar cell geometry, displayed metrics and history visibility.
- Configure animation intensity and speed independently of the underlying contribution data.
- Retained the original Infinitum output and legacy configuration behavior. No additional dependencies, API calls, secrets or workflow changes.
- Validate theme paths, settings and local declarative SVG templates before requesting metrics.

## v1.1.0

- Added an opt-in animated contribution heatmap with independent per-day timing and activity-based highlight intensity in both themes.
- Native SVG animation, with a static fallback and reduced-motion support; no new dependencies, API calls or workflow permissions.
- Added the optional `animate_activity` configuration setting, disabled by default and compatible with existing v1.0.0 configurations.
- Animation uses coarse daily contribution bands rather than publishing exact per-day counts.

## v1.0.0 release candidate

- Infinitum Form banner, technology stack, activity heatmap, and calendar-year history in adaptive light and dark SVGs.
- Default repository-token metrics and opt-in classic `read:user` metrics. Restricted contribution counts are shown separately when GitHub reports them.
- Scheduled and manual refreshes for public profile repositories, with placeholder activity graphics until the first successful run.
- Standard-library Python generator with offline regression tests for date boundaries, incomplete responses, token handling, and SVG rendering.
