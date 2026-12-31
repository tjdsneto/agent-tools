// How wide the list beside an entry can be, in px.
export const paneWidth = { min: 220, max: 560, usual: 300 }

export const between = (width: number) => Math.min(paneWidth.max, Math.max(paneWidth.min, Math.round(width)))
