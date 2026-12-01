# Seattle fish-market worker sprites

Created using the built-in image_gen tool from a real photographic reference. The sprites are stylized adaptations, not direct photograph cutouts.

Reference: [Port of Seattle — Flying Fish Lure Visitors and Revenue](https://www.portseattle.org/blog/flying-fish-lure-visitors-and-revenue).
Reference image: https://www.portseattle.org/sites/default/files/styles/detailpageimagesize/public/2023-07/230707_Blog_Cruise_econ_PikePL_Fish_Team_16x9_WEB.jpg?itok=DEfe-O7Y

## Final prompt

Use case: style-transfer. Create a production game sprite sheet adapting the actual Pike Place fish market workers in the attached photograph into detailed, crisp pixel art. Transparent background. Exactly 2 columns by 2 rows of equally sized cells, no text, no dividers. Use the leftmost black-shirt worker with gray cap for the LEFT COLUMN and the bearded blue-shirt worker with dark cap (third worker in photo) for the RIGHT COLUMN. Both wear orange waterproof bib aprons, preserve distinctive faces, caps, shirt colors, straps, warm skin shades. Full bodies with work trousers and rubber boots; inferred lower bodies consistent with workwear. Left-column man faces RIGHT; right-column man faces LEFT. TOP ROW: ready/waiting pose, elbows bent hands extended at waist/chest level toward center; BOTTOM ROW: throw/catch pose, both hands extended up and toward center. Each worker occupies only their own cell, complete head to boots, no cutoff. Identical baseline and size for each worker between poses, generous transparent padding between all four cutouts. No fish, no props, no market background, no shadows on ground. Detailed 16-bit pixel art, intentional square pixel clusters, readable facial expressions and apron folds, NOT smooth vector silhouettes, NOT low-detail block figures. Sprite sheet intended to be split at exact vertical and horizontal midpoints and displayed as 80-100 pixel tall workers in a desktop loading bar.

## Integration

The sheet is split at its exact midpoints. Poses share a common crop per worker and use nearest-neighbor scaling. Their feet align above the progress line. Both workers remain at the opposite bar endpoints as the window resizes. The salmon animation is decorative; the line continues to track batch progress.
