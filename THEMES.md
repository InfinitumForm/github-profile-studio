# Theme authoring

GitHub Profile Studio v1.2.0 supports local, versioned theme packages. A theme describes presentation only. The generator still owns the GitHub API requests, validated contribution data, date boundaries, privacy modes and aggregation logic. Changing a theme cannot enable private access.

## Select a theme

Set the optional `theme` property in `config.json`. Keep the rest of your profile configuration intact.

```json
{
  "theme": "midnight",
  "animate_activity": true
}
```

This illustrates the two optional fields; it is not a complete configuration file. Valid bundled themes are `infinitum`, `midnight`, `terminal` and `monochrome`. Theme names use lowercase ASCII letters, digits and hyphens, beginning with a letter or digit, up to 48 characters.

The default remains Infinitum. If the property is absent, legacy banner and stack templates in `templates/` remain in use where present. Explicitly selecting `infinitum` uses the new theme templates instead.

Run the existing metrics workflow on your default branch after selecting or editing a theme. For offline banner and stack preview:

```bash
python scripts/update_metrics.py --static-only
```

The offline command does not generate activity data. The activity asset changes only after a successful metrics run.

## Create your own theme

Copy `themes/infinitum/` to `themes/my-theme/`, edit the files, then select `my-theme` in your configuration.

```text
themes/my-theme/
    theme.json
    banner-light.svg
    banner-dark.svg
    stack-light.svg
    stack-dark.svg
    activity.svg
```

Both light and dark palettes are required. The activity template is shared between them; it receives the selected palette and the generated data blocks. The separate banner and stack templates allow different geometry or decoration by color scheme.

## Schema version 1

Start with the full bundled `theme.json`. All top-level keys are required.

| Field | Meaning |
| --- | --- |
| `schema_version` | Must be integer 1 |
| `name` | Human-readable name, 1-60 characters |
| `colors.light`, `colors.dark` | Required light and dark palettes |
| `calendar` | Cell geometry settings |
| `display` | Metric visibility, order and annual chart |
| `animation` | Animation intensity and speed |

Each palette requires six-digit hexadecimal colors for `background`, `border`, `primary`, `muted`, `accent`, `glow`, `highlight`, `banner_background`, `banner_primary`, `banner_muted` and `banner_decor`. The `heat` array contains exactly five hex colors in GitHub contribution-level order: no activity, then increasing activity levels one through four. Change these values to update the activity, banner and stack palette consistently when their templates use the color tokens.

### Calendar geometry

```json
{
  "cell_width": 12,
  "cell_height": 10,
  "column_step": 16.8,
  "row_step": 13,
  "radius": 2
}
```

The calendar uses seven rows and up to 53 columns within the 960-unit activity canvas. Width is 2-16, height is 2-12, column step is at least width plus 1 and at most 17, and row step is at least height plus 1 and at most 13. Radius cannot exceed half the smaller cell dimension. The full calendar must fit within its reserved slot. For circular cells, choose equal width and height and set radius to half that size. Keep row and column spacing within the allowed bounds.

### Visible metrics and history

```json
{
  "metrics": ["annual", "commits", "active_days", "created_year"],
  "show_history": false
}
```

The complete list of metric identifiers is `lifetime`, `annual`, `commits`, `active_days`, `pull_requests`, `reviews`, `public_repos`, and `created_year`. Select and reorder them without duplicates. An empty list hides all metric values. The remaining values fill the existing four-column grid; the calendar position is unchanged. Setting `show_history` to false hides only the year-by-year chart and uses the compact 365-unit dashboard height. Lifetime aggregation and API behavior are unchanged.

### Animation

```json
{
  "intensity": 0.8,
  "speed": 1.0
}
```

Intensity ranges from 0 (invisible highlight) to 1 (original strength). Speed ranges from 0.75 to 1.25, where 1 preserves the original timing. These settings affect the overlay only when the global `animate_activity` option is enabled. Independent date-derived timing, contribution-volume bands, inactive cells and reduced-motion support remain unchanged.

## SVG templates

Templates are UTF-8 files. A placeholder uses double braces and an uppercase token name. Use normal SVG presentation attributes, shapes, groups, transforms, gradients and local definitions. For example:

```xml
<rect width="960" height="270" fill="{{BANNER_BACKGROUND}}" />
<text x="44" y="116" font-size="46" fill="{{BANNER_PRIMARY}}">{{NAME}}</text>
```

Profile and metric block placeholders are text-position placeholders, not attribute values. The generator escapes user-provided profile text. Use palette tokens for attribute values. Palette keys other than `heat` are available as uppercase tokens, for example `{{BACKGROUND}}`, `{{ACCENT}}` or `{{BANNER_MUTED}}`. Heat colors are used by the generator when rendering individual cells.

Banner text tokens: `{{NAME}}`, `{{TITLE}}`, `{{EYEBROW}}`, `{{TAGLINE}}`, `{{SPECIALTIES}}`.

Stack text tokens: `{{GROUP1}}`, `{{GROUP2}}`, `{{GROUP3}}`, plus `{{LINE1A}}`, `{{LINE1B}}`, `{{LINE2A}}`, `{{LINE2B}}`, `{{LINE3A}}`, `{{LINE3B}}`.

Activity template tokens:

| Token | Output |
| --- | --- |
| `{{HEIGHT}}` | 500 with history or 365 without it |
| `{{FRAME_HEIGHT}}` | Dashboard height minus 2 |
| `{{ANIMATION_STYLE}}` | Reduced-motion CSS when animation is enabled |
| `{{TITLE_BLOCK}}` | Dashboard title and data-source caption |
| `{{METRICS_BLOCK}}` | Selected metric labels and values |
| `{{CALENDAR_BLOCK}}` | Daily contribution heatmap and optional overlays |
| `{{HISTORY_BLOCK}}` | Calendar-year chart, if enabled |
| `{{FOOTER_BLOCK}}` | Data qualification and generation timestamp |

All six activity block tokens must occur exactly once in text positions. Blocks are trusted SVG fragments generated by the renderer, using the existing absolute 960-unit dashboard coordinates. Place them in groups and apply SVG transforms to change their positioning. Preserve the data-source caption, timestamp and qualifications. Custom canvas changes and transforms are the theme author's responsibility; inspect both theme variants to avoid clipping. For custom banner geometry, automatic fitting is supported on numeric text positions in the standard 960-unit layout; more unusual layouts should be sized by the theme author.

Custom templates support declarative local SVG elements only. Scripts, event handlers, foreign content, external references, inline CSS and arbitrary custom animation elements are not accepted. Use presentation attributes and local gradient/clip references. The generator adds its own animation and reduced-motion style as needed. The SVG format is intentionally constrained; this validation is not a general-purpose sanitizer for untrusted SVGs. Review third-party theme files and code before installing them.

## Share a theme

Share the complete theme folder, document the supported schema version, and retain the project's MIT copyright notice when redistributing derived templates. Do not include generated activity images containing user data, API tokens, profile credentials or rendered private metrics. Use synthetic screenshots for public examples.
