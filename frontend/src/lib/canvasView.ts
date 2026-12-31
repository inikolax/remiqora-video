// The canvas's look, kept in this browser (not in the graph's document): «Превью» - cards with their pictures,
// «Компактно» - port rows and one line, for big graphs. And the node under the mouse, for its links' light highlight.
import { computed, reactive, watch } from 'vue'
import { GE } from './graphDoc'

export type CanvasView = 'preview' | 'compact'
const KEY = 'rv.graph.view'
const read = (): CanvasView => { try { return localStorage.getItem(KEY) === 'compact' ? 'compact' : 'preview' } catch { return 'preview' } }

export const CANVAS = reactive({ view: read() as CanvasView, hover: '' })
watch(() => CANVAS.view, (v) => { try { localStorage.setItem(KEY, v) } catch { /* private mode: this tab only */ } })

// the selected node has links: only then the others dim (a note or a lone node leaves the board as it is)
export const SEL_LINKED = computed(() => !!GE.sel && GE.edges.some((e) => e.source === GE.sel || e.target === GE.sel))

// one icon per data type: the port rows, the legend
export const PORT_ICON: Record<string, string> = { text: 'text', look: 'user', image: 'image', clip: 'film', video: 'video', audio: 'volume', lora: 'sliders', song: 'music' }
// links that carry a reference (dashed) vs the media stream (solid)
export const REF_TYPES = ['text', 'look', 'image', 'lora']

// what runs a node: a small badge in its header
export const RUNS_ON: Record<string, string> = { h3: 'gpu', krea: 'gpu', v2v: 'gpu', facefix: 'gpu', writer: 'llm', ffmpeg: 'cpu', user: 'input' }
