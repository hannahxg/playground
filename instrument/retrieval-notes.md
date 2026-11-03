# Retrieval notes

The instrument uses OpenAI CLIP ViT-B/32 and LAION CLAP HTSAT Unfused with the saved project embeddings. The comparison added up to three eight-second windows for curated equipment sounds and equipment candidates in the baseline top twelve. It kept the higher cosine similarity per recording and reused the middle-window scores elsewhere.

| Query | What changed |
| --- | --- |
| `seesaw creak` | The top five stayed in the same order. Two records had seesaw titles. The other three were named for swings. |
| `a single metal clank` | Additional windows promoted a tire swing, a longer playground recording and a squeaky swing. The title “Hitting metal pole” fell out of the top five. |
| `seesaw` (images) | The top five included a title identifying a seesaw and two titles identifying roundabouts. |
| `swing chains` (images) | Titles included monkey bars and a climbing frame. The ranking alone gave weak evidence for a swing-chain match. |

These are comparisons of ranks and source metadata. A listening review is needed to count playable hits, and a visual review is needed to confirm which objects appear in ambiguous image results. The prototype retains the original indexes and offers equipment filters to help narrow candidate sets.

