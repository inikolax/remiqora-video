// The English help, part two: the sections graph … env of help.ts (same ids and order).
// Every <dt> keeps its Russian term in data-term, so a "?" of the interface (which passes the Russian term) finds it.
import type { HelpSection } from './help'
import { icon } from './icons'

// ---- the graph's pictures: who works (the header's colour) and what a port carries, as on the canvas (lib/graphDoc.ts)
const WHO: Record<string, [string, string]> = {
  h3: ['var(--accent)', 'model shoots'], writer: ['var(--ok)', 'Writer (LLM)'], ffmpeg: ['#378ADD', 'join, ffmpeg and RTX'],
  krea: ['#f59e0b', 'Krea 2 draws'], v2v: ['#14b8a6', 'clip rebuild'], facefix: ['#2dd4bf', 'Krea 2 and LTX 2.3 fix faces'],
  user: ['var(--faint)', 'your data'], none: ['var(--rule-3)', 'canvas only'],
}
const PORT: Record<string, [string, string]> = {
  text: ['var(--soft)', 'text'], look: ['var(--ok)', 'look'], image: ['#e879f9', 'picture'], clip: ['#378ADD', 'scene'],
  video: ['#378ADD', 'video'], audio: ['#eab308', 'sound'], lora: ['var(--accent-hi)', 'LoRA'], song: ['#f97316', 'song'],
}
const pt = (name: string, type: string) => `<span class="pt" style="--p:${PORT[type][0]}"><i></i>${name}</span>`
const WHO_CHIPS = Object.entries(WHO).filter(([k]) => k !== 'none').map(([, [c, n]]) => `<span class="who-chip" style="--h:${c}"><i></i>${n}</span>`).join('')
const PORT_CHIPS = Object.entries(PORT).filter(([k]) => k !== 'video').map(([k, [, n]]) => pt(k === 'clip' ? 'scene, video' : n, k)).join('')
// a node as a card: the <dt> shows the English name and keeps the Russian one in data-term (the canvas's "?" passes it)
// a port with what to plug into it / where it goes: a row of the card's list
type Port = [string, string, string]
const portRows = (ins: Port[], outs: Port[]) => !ins.length && !outs.length ? '' : `<div class="nc-list">${
  ins.length ? `<span class="nc-h">Inputs</span>${ins.map(([n, t, h]) => `<div class="nc-row in">${pt(n, t)}<span class="nc-hint">${h}</span></div>`).join('')}` : ''}${
  outs.length ? `<span class="nc-h">Outputs</span>${outs.map(([n, t, h]) => `<div class="nc-row out">${pt(n, t)}<span class="nc-hint">${h}</span></div>`).join('')}` : ''}</div>`
const nodeCard = (titleRu: string, titleEn: string, who: string, ic: string, ins: Port[], outs: Port[], text: string) =>
  `<div class="node-card" style="--h:${WHO[who][0]}"><dt data-term="${titleRu}">${icon(ic, 15)}${titleEn}</dt><dd>${portRows(ins, outs)}${text.startsWith('<') ? text : `<p>${text}</p>`}</dd></div>`

// «Two endings» as a picture: scenes 1-2 shared, two third scenes, two assemblies, two outputs
const GW = 118, GH = 56
const gBox = (x: number, y: number, title: string, who: string, sub: string) => `<g transform="translate(${x} ${y})">
  <rect width="${GW}" height="${GH}" rx="9" class="gd-node"/><rect x="10" y="0" width="${GW - 20}" height="3" rx="1.5" fill="${WHO[who][0]}"/>
  <text x="11" y="23" class="gd-t">${title}</text><text x="11" y="41" class="gd-s">${sub}</text></g>`
const gEdge = (x1: number, y1: number, x2: number, y2: number, type: string, faint = false) =>
  `<path d="M${x1} ${y1} C${x1 + 36} ${y1} ${x2 - 36} ${y2} ${x2} ${y2}" stroke="${PORT[type][0]}" class="gd-e${faint ? ' faint' : ''}"/>
  <circle cx="${x1}" cy="${y1}" r="3.5" fill="${PORT[type][0]}"/><circle cx="${x2}" cy="${y2}" r="3.5" fill="${PORT[type][0]}"/>`
const S1 = [16, 92], S2 = [176, 92], KA = [336, 24], KB = [336, 160], JA = [490, 24], JB = [490, 160], OA = [652, 24], OB = [652, 160]
const R = (b: number[], dy: number) => [b[0] + GW, b[1] + dy] as const, L = (b: number[], dy: number) => [b[0], b[1] + dy] as const
const GRAPH_DIAGRAM = `<figure class="graph-pic" aria-label="Two endings: shared scenes 1 and 2, two different third scenes, two joins and two outputs">
<svg viewBox="0 0 786 236" role="img">
${[S1, S2, KA, KB].map((s) => [JA, JB].filter((j) => !(s === KA && j === JB) && !(s === KB && j === JA)).map((j) => gEdge(...R(s, 40), ...L(j, 38), 'clip', true)).join('')).join('')}
${gEdge(...R(S1, 20), ...L(S2, 20), 'image')}${gEdge(...R(S2, 20), ...L(KA, 20), 'image')}${gEdge(...R(S2, 20), ...L(KB, 20), 'image')}
${gEdge(...R(JA, 28), ...L(OA, 28), 'video')}${gEdge(...R(JB, 28), ...L(OB, 28), 'video')}
${gBox(S1[0], S1[1], 'Scene 1', 'h3', 'shared')}${gBox(S2[0], S2[1], 'Scene 2', 'h3', 'from scene 1’s frame')}
${gBox(KA[0], KA[1], 'Ending A', 'h3', 'from scene 2’s frame')}${gBox(KB[0], KB[1], 'Ending B', 'h3', 'from scene 2’s frame')}
${gBox(JA[0], JA[1], 'Join A', 'ffmpeg', '1 · 2 · A')}${gBox(JB[0], JB[1], 'Join B', 'ffmpeg', '1 · 2 · B')}
${gBox(OA[0], OA[1], 'Output A', 'ffmpeg', '1080p')}${gBox(OB[0], OB[1], 'Output B', 'ffmpeg', '1080p')}
<text x="16" y="178" class="gd-s">scenes 1–2 are shot once</text><text x="16" y="194" class="gd-s">and go into both versions</text>
</svg>
<figcaption>The «Two endings» piece. <span style="color:#e879f9">Pink</span> links: a scene’s last frame goes into the start of the next one; <span style="color:#378ADD">blue</span> links: shot scenes go into the join, the join into the output.</figcaption>
</figure>`

export const PART_B: HelpSection[] = [
  { id: 'graph', group: 'Storyboard', title: 'Graph', html: `
<p>«Show» → «Graph» on the «Script» step (or «Open on the canvas» on the «Montage» step) opens the same storyboard on a canvas: what each scene is shot from and where it goes next. The storyboard’s links are edited right on the diagram: drag a scene’s «frame» to the «start» of a later one, and that one becomes a continuation from this frame (a cutaway and a return); a click on a link selects the scene it leads into; the scene panel has «Start», «Takes» and «Scene LoRA». Everything is saved to the storyboard at once. Text, people and camera live in the cards; a separate graph with branches and a «Montage» is «Copy — project graph» at the top of the side panel, under the title (when nothing is selected).</p>
<dl>
<dt data-term="Узлы">Nodes</dt><dd>On the left: the heroes (or the world, in a video without people), the style and the LoRA. In the middle: the scenes, one chain per row; a long chain wraps every 6 scenes. On the right: the join, the music and the output. The header’s color is who does the work: purple, the model shoots; green, the Writer; blue, the join and RTX; gray, your files.</dd>
<dt data-term="Связи">Links</dt><dd>A scene’s last frame goes into the continuation’s «start» (in the chain’s color). The hero’s look goes into the «who» of the scene that opens a chain or changes the cast. A photo for Ref2VA goes into «faces», as a yellow dashed line. A scene’s own photo goes into its «start». Every shot scene goes into the join. The style and the LoRA act on all scenes, so they have no links.</dd>
<dt data-term="Состояние сцены">Scene state</dt><dd>The same words as on the video's screen: «from cache», «93 s», «step 5/8», «waiting for frame». Two more words exist only here: «will reshoot», the scene changed after it was shot, and «in cache», a frame with this key is already shot, though there is no finished video.</dd>
<dt data-term="Щелчок по узлу">Clicking a node</dt><dd>Highlights its links and dims the rest. On the right: the scene’s video, where it starts from, who is in the frame, the seed, the frame key and «Prompt for the model». «Open in storyboard» takes you to this scene in the cards.</dd>
<dt data-term="Холст">Canvas</dt><dd>The wheel zooms, dragging pans, as in ComfyUI. «Whole graph» shows the entire video. A long video opens on its first rows. «Go to scene» on the right takes you to a scene by its number.</dd>
<dt data-term="Копия — проект-граф">Copy — project graph</dt><dd>Makes a new project graph from the storyboard: each scene becomes a «Prompt» node with its prompt word for word and a «Scene» node with its seed. The keys are the same, so shot scenes come from the storyboard’s cache; nothing is copied or reshot. The storyboard itself stays as it was.</dd>
</dl>` },

  { id: 'edit', group: 'Shooting and video', title: 'Montage', html: `
<p class="lead">The fourth step: the shot scenes on a timeline. Here you trim the start and end of scenes, reorder chains, add transitions and put in your own track. Nothing is reshot: «Build video» joins the scenes from the cache following the montage.</p>
<dl>
<dt data-term="Обрезка">Trimming</dt><dd>Drag a clip’s left edge to trim the scene’s start, its right edge to trim the end; the scenes after it shift on their own, and the player shows the frame at the cut. For precision, use the clip panel: «Start» and «End» in seconds within the shot, the ‹ › arrows step by a frame. A clip is no shorter than 0.5 s. «As it was» brings the whole scene back.</dd>
<dt data-term="Экран">Screen</dt><dd>Like an editing program, all in one window: at the top, the project bar — the length, whether the montage is saved and whether the video is built from it, one main button: «Build video», or «Open the video» once the video is built from this montage; below it, the player above the timeline, and at the side the panel, a full-height column in five tabs: «Clip», «Color», «Sound», «Words», «Output». The selection opens its own: a clip, a seam or a piece «Over» opens «Clip», a sound or the track opens «Sound»; a clip picked while «Color» is open stays on «Color» — it is the one being colored. Empty «Over», «Music» and «Sounds» lanes are a thin line with their «+». The border above the timeline can be dragged to make the player bigger or smaller (a double click restores it). The panel moves by its handle, as on other screens: right, left or as a window.</dd>
<dt data-term="Стыки">Cuts</dt><dd>Above every cut between two clips is an icon showing what kind of cut it is: a <b>link</b> in the chain’s color, seamless (a continuation from the last frame, the picture flows on); a <b>yellow triangle</b>, a jump (the chain’s cut is trimmed, a different take comes before the continuation, or the speed is not 1×); a <b>bar</b>, a cut between different scenes; a <b>spark</b>, a flash; <b>two circles</b>, a dissolve; a <b>black dot</b>, through black. A click on the icon opens the cut in the panel: the two clips on either side, why it jumps, «Restore the cut» (ends as shot, the same take, 1×) or «Hide with a dissolve», the transition and its length, «Play the cut» from one and a half seconds before it (a double click on the icon does the same). <kbd>Delete</kbd> on a cut removes the transition. With nothing selected, the panel lists the jumping cuts.</dd>
<dt data-term="Переходы">Transitions</dt><dd>Each cut has one: <b>cut</b> (straight), <b>flash</b> (a cut with a white flash for 4 frames, doesn’t change the length; in a clip from a song, loud parts start this way by default), <b>dissolve</b> (picture and sound blend) or <b>through black</b>; a transition lasts 0.2–2 s. A dissolve shortens the video by its length: the scenes overlap. The selected clip’s panel has a «Cut before the clip» line; a click takes you to the cut.</dd>
<dt data-term="Цепочки">Chains</dt><dd>A continuation starts from the previous scene’s last frame, so the scenes of a chain always stay together: drag a clip and the whole chain moves, a blue bar shows where. An untrimmed cut inside a chain is seamless (a link above the cut). Trim such a cut and the picture will jump: a yellow triangle above the cut; «Restore the cut» in the cut’s panel puts it back as it was.</dd>
<dt data-term="Разрез, копия, убрать">Split, copy, remove</dt><dd><kbd>S</kbd> (or «Split») splits the clip at the playhead: two parts of one scene, the second continues the first seamlessly, and each can be trimmed, moved within the chain as a copy, slowed down. <kbd>Ctrl</kbd> <kbd>D</kbd> puts a copy of the clip right after it (a repeated moment, a «freeze frame» from a slowed copy). <kbd>Delete</kbd> removes the clip; if a scene has no clips left, it leaves the video but stays in the storyboard, and «Removed from the video» in the montage panel puts it back in place.</dd>
<dt data-term="Дубли">Takes</dt><dd>If a scene has several takes («Another take» in the storyboard), the clip panel has «Take» with thumbnails: the clip can use any of them, the storyboard doesn’t change (★ is the storyboard’s take, the continuations start from its frame). A different take before a continuation makes the cut jump; two parts of one take are seamless. The clip shows a «t» badge.</dd>
<dt data-term="Скорость">Speed</dt><dd>0.5–2× for each clip: the scene’s picture and sound slow down or speed up together (the sound keeps its pitch). The clip shows a «2×» badge; its length in the video changes and the scenes after it shift. A cut with a different speed is not seamless: a yellow triangle above the cut.</dd>
<dt data-term="Отмена">Undo</dt><dd><kbd>Ctrl</kbd> <kbd>Z</kbd> undoes any montage edit, even «As in the storyboard»; <kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>Z</kbd> or <kbd>Ctrl</kbd> <kbd>Y</kbd> redoes. Quick edits in a row (a slider) count as one step. The undo and redo buttons are above the timeline. <kbd>Esc</kbd> clears the selection, <kbd>M</kbd> turns the «Magnet» on and off. All keys: «Keys» in the project bar or <kbd>?</kbd>.</dd>
<dt data-term="Звук сцен">Scene sound</dt><dd>Plays with its scene’s picture. Each clip has its own volume (0–200 %, the «Scene sound» slider): quieter for background under a line from the next scene, louder for a quiet line. The track shows the sound’s waveform. Sound is cut in whole frames together with its picture and is never shifted, so lines stay on the lips. At a cut, a short 0.03 s smoothing prevents clicks; at a dissolve, the sounds blend.</dd>
<dt data-term="Музыка">Music</dt><dd>Your track, the same one as on the video's screen: volume, «scene sound under it», the second to start from, fade-in and fade-out. A click on the «Music» track shows these settings in the panel. No track: «Own track». <b>Ducks under scenes</b> is a 0–100 % slider («off» disables it): the track gets quieter on its own where scenes are loud (a line, a scream) and comes back in the pauses (a compressor keyed by the scene sound, 10:1 at 100 %); you hear it in the built video, not in the preview.</dd>
<dt data-term="Магнит">Magnet</dt><dd>A button above the timeline, present when the video has your own track; <kbd>M</kbd> does the same. When on, clip trimming and sounds snap to the track’s nearest beat, and the time ruler shows beats and bars (when the zoom allows). The choice is remembered in this browser.</dd>
<dt data-term="Склейки на доли">Cuts on beats</dt><dd>In the same place: every cut moves to the track’s beat before it, a clip gets shorter by less than a beat. Seamless chain cuts are left alone. If everything is already on beats, it will say so.</dd>
<dt data-term="Звуки">Sounds</dt><dd>The «Sounds» track holds your files (mp3, wav, m4a, flac, ogg): «+ Sound» puts a file at the playhead. A sound can be dragged along the track, its edges trim its start and end; the panel has the second of the video it starts at, volume, fade-in, fade-out, copy. Sounds play over the scene sound and the track; the files are kept in the project’s <code>sounds</code> folder.</dd>
<dt data-term="Поверх">Over</dt><dd>The «Over» lane above the video: a piece of the shot of any scene of the video (any shot take of it) covers the picture on its stretch, while the sound, the video’s length and the cuts stay as they were — an insert, another take over, a cutaway without changing the montage. «+ Over» puts a piece of the scene under the playhead at the playhead — another take of it if one is shot; the panel picks the scene, the take, the second of the video and the piece of the shot. Drag it along the lane (the magnet snaps it to beats), its edges trim it. The video’s color goes over it too; in DaVinci it goes to track V2 without sound.</dd>
<dt data-term="Слова на экране">Words on screen</dt><dd>The «Words» tab and the «Words» lane: lines over the video, burnt in by «Build video».<ul>
<li>the words and their times can be taken from the video's song;</li>
<li>or write a line yourself with «+» on the lane; drag it to move it, drag its edge to change its length;</li>
<li>six styles: Clean, Poster, Plate, Marker, Cinema, Neon; place, size, colours and highlighting the sung word;</li>
<li>download .srt: the words do not go into the DaVinci Resolve export.</li></ul></dd>
<dt data-term="Цвет ролика">Video color</dt><dd>The «Color» tab of the montage panel: at the top the look, one color for all scenes: «As shot», «Film», «Warm», «Cool», «Teal and orange», «Black and white» or your own LUT, «Load LUT (.cube)». <b>Match scenes’ color</b>: each clip is pulled 60 % toward the video’s average color and contrast, so scenes from different models and takes stop jumping in color. You see it in the built video; the preview shows it as shot. No frames are added or lost, the cuts stay in place. Below: <b>LUT strength</b> (your table only part of the way: 50 % is halfway), <b>Vignette</b> (darker towards the corners) and <b>Film grain</b> (new in every frame; still in the preview), over the whole video. <b>Before / after</b>: hold the button and the player shows the video as shot, without any color; let go and the color is back.</dd>
<dt data-term="Плеер">Player</dt><dd>Plays the montage in the browser: two videos taking turns, dissolves and black done with transparency, the scene sound and the track at their own volume. Space plays / pauses, ← → steps a frame, Shift + ← → a second, Home / End go to the start and end. It may stutter slightly at a cut; in the built video everything is exact.</dd>
<dt data-term="Собрать ролик">Build video</dt><dd>A queue job, like «Shoot video»: scenes not yet shot get shot, the rest come from the cache; then the join following the montage, the track, 1080p / 4K / HDR / 48 fps. The button is always in the project bar, and next to it whether the video is built from this montage («Video built from the montage», «from an earlier montage», «not built», «There are unshot scenes», and then «Shoot and build»). On the video's screen, after montage edits: «Build from the montage».</dd>
<dt data-term="Связь с раскадровкой">Link to the storyboard</dt><dd>The montage is stored in the project, its scenes by their own number, which doesn’t change. A reshot scene stays the same clip with its trims; a deleted one leaves; a new one goes after the scene before it. «As in the storyboard» erases the montage edits. Without edits, the video is built the same way as always.</dd>
<dt data-term="Для DaVinci Resolve">For DaVinci Resolve</dt><dd>The button in the montage panel (nothing selected) asks for a folder (next time the dialog opens in the same place), creates a «Video name · Resolve» folder in it with an FCPXML timeline and the files it plays, and opens it. Exporting again recreates this folder. If a foreign folder with that name is already there, it isn’t touched: the export goes to «… 2». In Resolve: File → Import → Timeline. The scenes go onto a video track with their sound, with trims, speed, dissolves and volume. The track and the sounds go onto their own tracks, with volume and fades. A flash becomes a marker. Track ducking and the video color are not carried over: Resolve does them its own way, and your LUT is placed next to the timeline. An unshot scene arrives as an empty gap of its length labeled «Scene N — not shot»: shoot it and export again. The graph’s montage can’t be exported this way yet.</dd>
</dl>` },

  { id: 'graph-edit', group: 'Graph', title: 'Project graph', html: `
<p class="lead">A video built from nodes on a canvas: scenes, photos, LoRA, joins, music and outputs, with any links between them. The graph is for branches and versions: two endings from shared scenes, a short and a long version, a scene that starts from a frame of any other one. For a straight «idea → scenes» video, the storyboard is simpler.</p>
${GRAPH_DIAGRAM}
<div class="tip"><b>How to start.</b> On the home page — «Build on the canvas» or «The canvas and its templates»: a click on a template or on «Empty canvas» opens the canvas at once. Another way is <a href="#/help/make">«Build a graph»</a>. The first time, the easiest is the «Idea → Writer → video» template: the idea and the heroine are already filled in and connected to the Writer, and a note next to them says what to press. «Copy — project graph» from a storyboard gives the same storyboard as nodes, with all shot scenes taken from its cache.</div>
<ol class="flow steps">
  <li><b>Add nodes</b><p>«Add» above the canvas opens the list of nodes with a search; at the bottom, what the node under the cursor is for and what it takes and gives.</p><ul>
    <li>A node is selected: «Will link to…» on top shows what usually goes after it and before it. The new one goes next to it and links when the ports match: select the Idea and add a Writer, and «text» goes into «idea».</li>
    <li>Nothing selected: «Recent» on top, and the node goes to the middle of the screen.</li>
    <li>The search looks in names and descriptions: <kbd>↑</kbd> <kbd>↓</kbd> pick, <kbd>Enter</kbd> adds, <kbd>Esc</kbd> closes.</li>
    <li>A dimmed node can't link to the selected one, but you can still add it. «Note» and «Group» are at the bottom.</li>
    <li>«Templates» is a ready piece of graph. Nodes move with the mouse, the panel on the right edits the selected one.</li></ul></li>
  <li><b>Watch «Next»</b><p>The selected node’s panel has «Next»: the next step for that very node («Connect the Idea», «Press «Write»», «Expand into scenes», «Connect «scene» to a Join»). What a node is missing also shows on the card itself, as a dashed badge.</p></li>
  <li><b>Link the ports</b><p>Drag from an output on the right to an input on the left <b>of the same color</b>: text to text, picture to picture. A square input takes several links, a round one takes one: a new link replaces the old.</p></li>
  <li><b>Shoot</b><p>«Make the video» above the canvas takes the whole graph to the finished video and stops where it is worth a look. Step by step: «Shoot all» in the project panel shoots what the outputs need and takes the rest from the cache. «Shoot up to here» on a node shoots only it and what it needs.</p></li>
  <li><b>Try versions</b><p>«Another take» on a scene, «Duplicate branch» for a second ending, several outputs for several versions of the video.</p></li>
</ol>
<h3>Keys</h3>
<div class="keys-grid">
  <span><kbd>Shift</kbd> + box</span><span>select several nodes</span>
  <span><kbd>Ctrl</kbd> + click</span><span>add a node to the selection</span>
  <span><kbd>Ctrl</kbd> <kbd>A</kbd></span><span>select all</span>
  <span><kbd>Esc</kbd></span><span>clear the selection</span>
  <span><kbd>Delete</kbd> <kbd>Backspace</kbd></span><span>delete the selection</span>
  <span><kbd>Ctrl</kbd> <kbd>C</kbd> · <kbd>Ctrl</kbd> <kbd>V</kbd></span><span>copy and paste, with the links between the nodes</span>
  <span><kbd>Ctrl</kbd> <kbd>D</kbd></span><span>duplicate the selection</span>
  <span><kbd>Ctrl</kbd> <kbd>Z</kbd></span><span>undo</span>
  <span><kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>Z</kbd> · <kbd>Ctrl</kbd> <kbd>Y</kbd></span><span>redo</span>
  <span><kbd>?</kbd></span><span>the key sheet, the same list in a separate window (the «Keys» button above the canvas)</span>
</div>
<p class="note">The keys work on any keyboard layout. In an input field they belong to the field: <kbd>Ctrl</kbd> <kbd>A</kbd> there selects the text. One undo step is one save of the graph; a pause in typing is a step too.</p>
<h3>More</h3>
<dl>
<dt data-term="Свёрнутые входы">Folded inputs</dt><dd>A node shows its linked inputs; the rest open with «+ N more inputs», «− fold inputs» hides them. While you drag a link, the inputs it fits show by themselves.</dd>
<dt data-term="Сделать ролик">Make the video</dt><dd><p>One button above the canvas, the whole way in order:</p><ul>
<li><b>the script</b> — the heroes' looks and the writers not written yet, expanded into scenes at once;</li>
<li><b>the frames</b> — the pictures the scenes start from;</li>
<li><b>the shooting</b> — the scenes, the join, the output. A step with nothing to do is skipped.</li></ul>
<p>The stops — the arrow beside the button:</p><ul>
<li>«after the script» and «after the frames», both on; the project remembers the choice;</li>
<li>at a stop the job ends and the video card is free: edit what you need and press «Continue»;</li>
<li>it goes on from what is really done: a restart of the studio, edits and nodes made by hand do not break it.</li></ul>
<p>Your edits are not lost:</p><ul>
<li>an expanded script is never rewritten by itself. The idea has changed — a question beside the button: «Rewrite the script» or «Shoot as it is»;</li>
<li>the canvas has scenes, but not this writer's (your own template, a copied node, an older project) — a question too: «Add its scenes» or «Shoot as it is»;</li>
<li>on a rewrite the nodes you edited stay;</li>
<li>an error is shown on its node: fix it and press «Continue».</li></ul></dd>
<dt data-term="Снять всё">Shoot all</dt><dd>Only shoots what is on the canvas already, without the script and the stops: in the project panel and in the arrow's menu of «Make the video». One job in the queue. The order: pictures, then scenes (scenes of one model in a row and scenes with Ref2VA in a row, to switch models less often), «Video → video», «Scene sound», frames, joins and montages, music, outputs. An error stops only its own branch; the others get finished. «Stop after the current node» works as on the video's screen.</dd>
<dt data-term="Снять до сюда">Shoot up to here</dt><dd>On the selected node: shoots it and everything it needs, and nothing after it.</dd>
<dt data-term="Кэш и ключи">Cache and keys</dt><dd>Each scene has a key made of the prompt (in the form the model will get it), the seed, size, length, model, LoRA, the start and last frame, the photo for Ref2VA and the voice sample — the same as in the storyboard. Edit a scene and its key changes, along with the keys of everything that starts from its frame; neighboring branches are untouched. A node with a new key shows «to shoot».</dd>
<dt data-term="Сценарист и герой">Writer and hero</dt><dd>They work only by button: «Write», «Describe from photo». If an input changed, the node is marked «Rewrite». «Rewrite outdated» on the right runs all such nodes in one job, so the Writer’s model loads once.</dd>
<dt data-term="Длина сцены">Scene length</dt><dd>Each scene has its own: 3–15 s, but no longer than the graph’s model shoots (LTX 10 s, WAN 5 s); 5 by default (a slider and 3 · 5 · 8 · 10 · 15 buttons in the scene panel). The length is part of the key: change it and the scene will be reshot. The timeline of the prompt fields stretches to the length of the scene it feeds; «Frame at a moment» stays within that scene’s length. H3 was trained on 5–15 s: 3–4 s will shoot, but it’s outside what it’s used to.</dd>
<dt data-term="Реплики">Lines</dt><dd>The «Prompt» panel has a «Lines» section: who speaks, how and what, in the video’s language. «Who» is how the hero is named in the prompt: <code>The heroine</code>, <code>Character 2</code>, <code>The man</code> (suggestions come from the text). The server inserts the line into the timeline as a separate row (<code>[1s-3s] The man says with a smile, in Russian: "…"</code>), and the voice goes first in the <code>Audio:</code> line; on the scene, «Prompt with lines» shows what the model will get. About 2 words per second of the scene. «Suggest»: the Writer reads the prompt and suggests lines for those in it (by button). Lines from the storyboard via «Copy — project graph» and from the Writer via «Expand into scenes» land here too, and the scene keys don’t change.</dd>
<dt data-term="Дрейф лица">Face drift</dt><dd>With people, the face slowly drifts if scenes keep starting from the previous one’s frame. As in the storyboard, after three continuations in a row a scene shows «face may drift»: start a new scene or connect the hero’s photo to the «faces» input — Ref2VA (H3 only) checks the face against the photo, and the count starts over. With no people in the prompt, there is no warning.</dd>
<dt data-term="Дубли">Takes</dt><dd>«Another take» on a scene shoots it again with a different seed. All takes are kept in the cache; the chosen one goes into the join and into the continuations after it. «Clear takes» moves the unchosen takes and the files no node refers to anymore to the Windows Recycle Bin.</dd>
<dt data-term="Дублировать ветку">Duplicate branch</dt><dd>Copies a node and everything after it, with the copied scenes’ prompts and the links that enter the branch from outside. This is how scene 3 becomes a second ending: a copy of the scene, its own join and its own output, while scenes 1–2 are shared and shot once.</dd>
<dt data-term="Упорядочить">Arrange</dt><dd>A button above the canvas: the nodes line up along the flow from left to right — idea and heroes, prompts, scenes, join and output; what only feeds another node (a track, LoRA, a photo) goes right before it. Each chain of scenes gets its own row, many chains go into several columns, the video’s tail on the right. A group is arranged inside and placed as a block, its frame fits itself; notes go in a row at the top. Then the nodes move up or down so that an output sits level with the input it feeds: one output into one input is a straight line; one output into several is level with the middle one; nodes never overlap. With two or more nodes selected, only they are arranged. After that the links are drawn as «steps», unless «smooth» was chosen for the graph. Ctrl+Z puts things back.</dd>
<dt data-term="Линии">Lines</dt><dd>A switch above the canvas: how this graph draws its links. «Smooth» is a curve, as before; «steps» are right angles with rounded corners, the turn in the gap before the node's column; «straight» is a segment. A link's colour is its port type, as always. The choice is kept in the graph itself; older graphs stay «smooth» until «Arrange» is pressed or another look is picked. Ctrl+Z undoes it too.</dd>
<dt data-term="Шаблоны">Templates</dt><dd>The «Templates» button above the canvas and «The canvas and its templates» on the home page open the <b>«Canvas gallery»</b> — every template as a card, built-in (simple to complex) and yours.<ul><li>A card: a cover — a still of a video of the kind or the graph drawn as dots coloured by step, the name, what it is for, what to give (photo, song, hero), the models and a draft’s time on this graphics card.</li><li>Two shelves: «Ready graphs» and «Pieces». The home page shows ready graphs only; on the canvas the window opens on pieces. Your own templates are on both.</li><li>A piece connects itself: select one node of the fitting type (the card says which). A taken input is not overwritten — a message names it. Ctrl+Z takes the whole insertion back. With nothing fitting selected, the piece lands whole.</li><li>«Fill this in» on a node — an empty input you have to give: photo, song, track, hero, idea, prompt, own video. The mark goes once the field is filled.</li><li>Pills on top — Story, Clip, From a photo, Outfit, Beat, Series, Techniques, Mine; a search next to them.</li><li>The mouse over a card — a big preview beside it; a click — the details: what it does step by step, what to give, «Open canvas» (home) or «Insert into canvas» (canvas), «JSON».</li><li>«Load from JSON» makes a file your template; on the canvas — «Save as template» and «Download as JSON».</li></ul>Each template has a note on what to do first.</dd>
<dt data-term="Шаблоны в JSON">Templates as JSON</dt><dd>«Save as template»: the selected nodes (or the whole graph) become your template in <code>data\\graph_templates</code>. «Download as JSON» and «JSON» on the card give a file you can edit, pass to someone or keep. «Load from JSON» turns a file into your template again; a taken name gets «(2)», nodes of unknown types and links between ports of different colors are skipped, and a message says how many. A project’s <code>graph.json</code> is accepted too. Project files (photos, tracks) and the Writer’s result don’t go into a template; load them into the nodes again.</dd>
<dt data-term="Собрать раскадровку">Build a storyboard</dt><dd>Only from a straight graph: one output, one join, each scene 5 s long starting from nothing, from a photo or from the previous scene, the same LoRA everywhere. Ref2VA faces become storyboard heroes with photos (a hero from a «Hero» node keeps its look), and each scene remembers its faces in their order. The result is a new storyboard with its own prompts, the same seeds and keys; the shot scenes are already in it.</dd>
</dl>` },

  { id: 'make', group: 'Graph', title: 'Build a graph (experiment)', html: `
<p>The «Build a graph» button in the header (or in the Lab). One form — the studio lays it out as a graph on the <a href="#/help/graph-edit">canvas</a>. Then open and edit it or shoot at once. The section is experimental: the home page's autopilot works separately. Open: <a href="#/make">«Build a graph»</a>.</p>
<dl>
<dt data-term="Что снимаем">What we shoot</dt><dd><ul>
<li><b>Story</b> — idea → writer → scenes;</li>
<li><b>Clip</b> — a song and its piece → the clip writer;</li>
<li><b>Beat clip</b> — the song's drop, a faceless hero, 9:16;</li>
<li><b>Film</b> — the «Film» template: heroes and lines;</li>
<li><b>Series</b> — the «Series» template: bible, screenplay, shots;</li>
<li><b>From a template</b> — any canvas template: fill its inputs.</li></ul></dd>
<dt data-term="О чём">What it is about</dt><dd><ul>
<li><b>Idea</b> — one line for a clip and a beat clip;</li>
<li><b>Song</b> and <b>piece</b> (clip): all of it, the best minute, 30 s, your own — from which second and how long (no shorter than 5 s);</li>
<li><b>Series</b>: the kind (live film or cartoon), your own script, the series world, characters;</li>
<li><b>Template</b>: the choice and its inputs.</li></ul></dd>
<dt data-term="Кто и что в кадре">Who and what is in the shot</dt><dd><ul>
<li><b>Actors</b> from the Library — up to three, one in a clip; the actor needs a picture;</li>
<li><b>Photo</b> — the hero's face or the first frame (story, film);</li>
<li><b>Hero in your own words</b> and who it is (not for a clip);</li>
<li><b>Things taking part</b> — items from the Library (story, clip, film, template);</li>
<li>for a beat clip — a faceless hero (a preset or your own).</li></ul></dd>
<dt data-term="Как выглядит">How it looks</dt><dd>Look, length, who is in the shot, frame (a beat clip is always 9:16), genre (beat clip). In the more settings — quality (final by default), model, LoRA, music in words, name.</dd>
<dt data-term="Что получится">What you get</dt><dd>On the right — a scheme of the graph to be built (dashed parts appear after «Expand into scenes»), a summary and an estimate for the GPU. The form is remembered in the browser.</dd>
<dt data-term="Собрать граф и Снять">Build and Shoot</dt><dd><ul>
<li><b>Build</b> only makes the canvas: nothing is written or drawn (except translating a hero given in words — one writer call);</li>
<li><b>Shoot</b> queues «Shoot all» if the graph has no writer; otherwise it opens the canvas — press «Make the video» there;</li>
<li>a required empty input blocks shooting until it is filled.</li></ul></dd>
<dt data-term="Что строится">What is built</dt><dd><ul>
<li>Story and clip — a canvas like «Build on the canvas» from the home page;</li>
<li>beat clip, film, series and «from a template» — the matching template filled with your data;</li>
<li>the form's heroes replace the template's example heroes; the video's LoRA is one LoRA node.</li></ul></dd>
<dt data-term="Чего форма не делает">What the form refuses</dt><dd><p>The studio refuses and explains:</p><ul>
<li>a song in a story, film or series — a story is shot without a song;</li>
<li>a clip with a photo and an actor at once, a clip with a hero in words, too long a clip idea;</li>
<li>actors and a hero in words together (except a beat clip);</li>
<li>a beat clip with no song, with a photo, with a video LoRA, with an empty own hero, or with a model other than H3 and LTX 2.5;</li>
<li>a series with items, with a photo as the first frame, or with no idea or script; a film with no idea;</li>
<li>no template picked, or something given that the template has no input for;</li>
<li>items for a template with no writer.</li></ul></dd>
<dt data-term="Дальше на холсте">Then on the canvas</dt><dd>«Make the video» — the whole way at once. Step by step: «Write» → «Expand into scenes» → «Shoot all».</dd>
</dl>` },

  { id: 'graph-nodes', group: 'Graph', title: 'Graph nodes', html: `
<p class="lead">Each node does one thing. The header’s color is who does the work, a port’s color is what goes through it; only ports of the same type can be linked («scene» and «video» share one color, blue, but can’t be linked).</p>
<div class="legend-row">${WHO_CHIPS}</div>
<div class="legend-row">${PORT_CHIPS}</div>
<h3>Writer</h3>
<dl class="node-cards">
${nodeCard('Идея', 'Idea', 'user', 'bulb', [], [['text', 'text', 'a couple of sentences in your language, into the Writer’s «idea» input']], '<p>What the video is about, in your language. «What to make from the idea» is below the text:</p><ul class="nc-modes"><li><b>Video prompt</b> — an English prompt for the scene model; the links to scenes move onto it.</li><li><b>Picture prompt</b> — one still frame for Krea 2 / FLUX.2; the links to pictures move onto it.</li><li><b>Script</b> — a draft of 3–8 scenes into a «Note» beside it.</li><li><b>Ask the writer</b> — a free talk about the idea into a «Note».</li></ul><p class="nc-hint">No mode picked — the links decide: pictures → a picture prompt, scenes → a video prompt, both → two prompts. Everything runs only by its button.</p>')}
${nodeCard('Герой', 'Hero', 'writer', 'user', [['photo', 'image', 'a dressed picture of the hero, optional']], [['look', 'look', 'the hero’s description, into the Writer’s «heroes» input'], ['picture', 'image', 'the hero’s photo, into a Scene’s «faces» input (Ref2VA)']], '<p>Photo, «Who is it» (person, animal, robot, creature), gender and age for a person only, look and outfit in English. «Describe from photo» fills them in by button. You can describe the hero in your language and press «Translate to English»: the Writer splits the description into look and outfit.</p><p>The «photo» input is the hero’s picture instead of its own photo:</p><ul><li>wire a «Picture» with «Put the outfit together from the references» ticked (or a «Photo»): it becomes the hero’s picture for the Writer and a Scene’s faces;</li><li>the hero waits until the picture is drawn, and the writer re-plans when it changes;</li><li>an actor from the library keeps their look, the outfit becomes the pieces wired into that picture;</li><li>«Describe from photo» describes the picture on the input;</li><li>a picture made of this very hero won’t do: that is a loop.</li></ul>')}
${nodeCard('Сценарист', 'Writer', 'writer', 'quill', [['idea', 'text', 'what the video is about, from an «Idea» node'], ['heroes', 'look', 'who is in the frame, from «Hero» nodes, several if you like']], [], 'Writes a storyboard from the idea and the heroes («Write»). «Expand into scenes» places prompts and scenes, a join and an output to the right; after «Rewrite», the same nodes get new texts and keep their seeds.')}
${nodeCard('Песня', 'Song', 'user', 'music', [], [['song', 'song', 'bars, parts, words and the piece, into the Clip writer’s «song» input'], ['track', 'audio', 'the song itself, into a Montage’s «track» (on the bars) or a Scene’s «voice»: LTX 2.3 shoots to it']], 'A song for a clip: upload the file and its bars and parts are found at once. «Recognise the words» (Demucs + Whisper, ~40 s on the GPU) gives singing scenes; without it the clip writer recognises the words itself before «Write». The piece: the whole song, «the best minute» (about a minute with the first chorus, as the «Song → clip» button takes it) or your own — from which second and how long; the piece snaps to the bars.')}
${nodeCard('Сценарист клипа', 'Clip writer', 'writer', 'pen', [['song', 'song', 'from a «Song» node'], ['idea', 'text', 'a line of idea or mood, optional'], ['heroes', 'look', 'one «Hero»: a photo or a look, optional']], [], 'The «Song → clip» button’s writer, in the graph: «Write» cuts the song’s piece into scenes on the bars (loud parts shorter), marks the singing ones and the inserts without a face, writes the treatment and every scene; the singers get a push-in or an orbit; the delivery and the look come from «Project style». «Expand into scenes» puts «Prompt → Scene» chains as long as their bars on the right (a part of the song is a row), frames with the hero (FLUX.2 Klein from the hero’s photo, without one from a Krea 2 portrait), <b>places</b> as the button has them: the writer groups the scenes into a few places, each gets its own Krea 2 «Picture» (the empty set), and a scene’s frame is drawn in its place (the face the first reference, the place the second); inserts without a face start from a frame of the place itself; scenes from a picture are shot with a <b>pre-roll</b> — 8 frames before their bar, the montage cuts the still start; the model that sings to the track for the singing scenes, a «Join on the bars» with the song, the hero’s face on its «face» input and «Check the faces» on, and an «Output». A script written before 3 November 2026 expands as before — without places, pre-rolls or the face check (press «Rewrite» to get them). Again — it updates only its own nodes: your nodes and links stay untouched, and it asks about its own ones you edited — replace them or keep them. From then on it is an ordinary graph: your own intro, two endings, a short and a long version, a style LoRA, one scene by another model.')}
${nodeCard('Сериал', 'Series', 'writer', 'layers', [], [['text', 'text', 'the bible, into the Screenplay’s «series» input']], '<p>The series bible the «Screenplay» reads: title, look, world, characters and «Previously». Details: <a href="#/help/series">«Series and episodes»</a>.</p>')}
${nodeCard('Сценарий', 'Screenplay', 'writer', 'quill', [['idea', 'text', 'what the episode is about, from an «Idea» node'], ['heroes', 'look', 'who is in the shot, from «Hero» nodes'], ['series', 'text', 'the bible, from a «Series» node']], [], '<p>The episode’s text: a row per line or action. «Expand into shots» puts a Prompt and a Scene on the right for every row. Details: <a href="#/help/series">«Series and episodes»</a>.</p>')}
</dl>
<h3>Scenes</h3>
<dl class="node-cards">
${nodeCard('Промт', 'Prompt', 'user', 'text', [], [['text', 'text', 'an English prompt, into the «prompt» input of a Scene, a Picture or «Video → video»']], 'What is in the frame and what the heroes say, for the graph’s model (H3, LTX or WAN), as text or by fields, as in the Lab. The line «Continue seamlessly from &lt;Picture 1&gt;.» is added by itself if the scene starts from a frame. «Lines»: what the heroes say, in the video’s language; they go into the timeline and the sound.')}
${nodeCard('Фото', 'Photo', 'user', 'image', [], [['picture', 'image', 'into a Scene’s «start»: the first frame (cropped to the frame); into «faces»: a face for Ref2VA']], 'Your picture from disk.')}
${nodeCard('Своё видео', 'Own video', 'user', 'camera', [], [['scene', 'clip', 'into «Video → video», «Faces», «Frame», «Scene sound», a Join, a Montage or a Beat montage']], '<p>Your own video as the source clip: mp4, mov, webm or mkv, up to 500 MB.</p><ul class="nc-opts"><li><b>The piece</b>«From second» and «How many seconds»; empty: the whole video, 180 s at most.</li><li><b>Working copy</b>24 frames a second, no larger than the project’s final frame, with sound (or silence). Made by the CPU when run.</li></ul><p class="nc-note">Only your own video or one you have the rights to, with the consent of the people in it.</p>')}
${nodeCard('Предмет', 'Item', 'user', 'layers', [], [['picture', 'image', 'a photo of the thing, into a Picture’s «references»'], ['text', 'text', 'the thing’s description']], 'A thing from the Library: clothes for the hero (in «Put the outfit together») or an object in the shot. Picked in the node’s panel.')}
${nodeCard('Картинка', 'Picture', 'krea', 'brush', [['text', 'text', 'what to draw, from a «Prompt» or an «Idea»'], ['refs', 'image', 'FLUX.2 Klein only: a photo, a hero or another picture (up to five); Krea 2 has no such input']], [['picture', 'image', 'the drawn frame, into a Scene’s «start»']], '<p>Draws a frame for a Scene’s «start». The model is set in the «Who draws» field: «As in Settings» or one chosen for this node only.</p><ul class="nc-opts"><li><b>MOSS Image</b>Instead of Krea 2, also from the prompt alone; with its own LoRA.</li><li><b>FLUX.3 Klein</b>Instead of FLUX.2 Klein, a closer face; without LoRA.</li><li><b>Krea 2</b>From the prompt alone, at the video’s final frame size (a draft scene takes it scaled down). About 3.5 s (the first picture after video about 10 s). A Krea LoRA with a strength can be added.</li><li><b>FLUX.2 Klein</b>From the prompt, from the pictures on the «refs» input, or from both, about 4 s:<ul><li>without references — a picture from the text;</li><li>with references — the same face, hair and clothes in a new place and angle;</li><li>an edit of the picture itself: «replace the background with a beach, the rest the same» — the translator keeps the reference’s frame;</li><li>with no prompt — a new photo of the person in the first reference.</li></ul>In the prompt the references are «the first image», «the second image». Its own LoRA comes from the folder in «Settings» → FLUX.2 Klein.</li></ul><p class="nc-note">A picture with the hero’s face (a frame from their photo or portrait, a portrait for scenes’ «faces») is drawn on several seeds — the «Variants» field, 3 by default — and the likest stays: the face’s likeness, its size, for a singing scene an open mouth. Once a variant is alike, the rest are not drawn.</p><p class="nc-note">A prompt that feeds both a Scene and a Picture is translated twice: for the scene in the video model’s form, for the picture as a still for its model (the Prompt’s «For the picture» field).</p>')}
${nodeCard('Сцена', 'Scene', 'h3', 'clapper', [['prompt', 'text', 'what is in the frame and what is said, from a «Prompt» node'], ['start', 'image', 'the first frame: a «Photo», a «Picture» or the «Frame» of the previous scene'], ['end', 'image', 'the frame the scene arrives at, LTX only'], ['faces', 'image', 'the hero’s photo: Ref2VA keeps the face, H3 only'], ['LoRA', 'lora', 'LoRA sets from a «LoRA» node; a LoRA from a sample also changes the model that shoots'], ['scene', 'clip', 'the sample clip for IC-LoRA and Ref2VA LoRA: its length and frame are used'], ['voice', 'audio', 'the voice sample for ID-LoRA, from a «Track» or a «Scene sound»'], ['sound', 'audio', 'a ready sound H3 draws the scene under: the lips follow it and it is the clip’s sound; from a «Track» (recorded or uploaded) or a «Scene sound». A «Prompt» line has its own recording too: the «Own sound» button']], [['frame', 'image', 'the last frame, into the «start» of the next scene'], ['scene', 'clip', 'the shot clip, into a Join, a Montage, a Frame, a Scene sound or «Video → video»']], '<p>Shot by the graph’s model: H3 3–15 s, LTX up to 10 s, WAN 5 s without sound; 5 s by default. Without a «start» it is shot from the prompt alone, with a «start» from the picture, with an «end» it arrives at the picture.</p><p><b>Checks.</b> A shot scene is checked as «Make the video» checks it: black frames, frozen, a jump inside, a heavy smear, a face that is not the hero’s; in a clip’s singing scene, whether the lips move to the voice. A serious finding means a new take with another seed: the better one goes into the video, both stay in «Takes». How many times: the «Retakes» field (1 by default, 0 only checks); what was found and shot again is in the scene’s panel.</p><p><b>From a sample.</b> A LoRA that reads a sample goes into the «LoRA» input (in the «LoRA» node, the «From a sample» group), and the scene is shot by that LoRA’s model:</p><ul class="nc-opts"><li><b>IC-LoRA and H3’s Ref2VA LoRA</b>Remake the clip from the «scene» input: Alpha-Gen, 3DREAL, CrossView, upscale.</li><li><b>LTX 2.3’s ID-LoRA</b>Shoots a talking hero: the face from «start», the voice from a piece of a «Track» in the «voice» input (from which second and how long is in the scene panel, 5 s is best). The prompt is in [VISUAL] / [SPEECH] / [SOUNDS] or plain text with lines. WeSpeaker measures how close the voice is to the sample: «sounds like it» from 0.6, «doesn’t» below 0.4, «partly» in between; music in the sample lowers the score.</li></ul><p class="nc-note">The shot clip is checked as in the storyboard: «In the clip: …» in the panel and a badge on the node. Takes, continuations and montage work as for any scene.</p>')}
${nodeCard('Видео → видео', 'Video → video', 'v2v', 'film', [['scene', 'clip', 'the clip to remake, from a Scene or another «Video → video»'], ['prompt', 'text', 'if the LoRA asks for a prompt, from a «Prompt» node'], ['picture', 'image', 'the character to swap in (Character-Swap), from a «Photo»'], ['LoRA', 'lora', 'LoRA with strengths, from a «LoRA» node']], [['scene', 'clip', 'the remade clip, into a Join, a Montage, a Frame or the next «Video → video»']], '<p>The clip again, through a LoRA that reads the clip itself. The LoRA is chosen in the node:</p><ul class="nc-opts"><li><b>IC-LoRA for LTX 2.5</b>Alpha-Gen removes the background, Restore, Deblur…</li><li><b>IC-LoRA for LTX 2.3</b>3DREAL turns a 3D render photorealistic, CrossView gives another camera position, upscalers make the clip bigger.</li><li><b>Ref2VA for H3</b>Character-Swap replaces the hero with the character from the picture.</li></ul><p><b>Transparent background.</b> Alpha-Gen gives a mask and a clip with a transparent background. In the node panel it downloads for editing (MOV ProRes 4444: DaVinci, Premiere) and for the web (WebM: browsers, OBS). A regular player doesn’t show transparency and plays the whole clip.</p><p class="nc-note">How to run a LoRA comes from its profile: whether it needs a prompt and what word the prompt starts with, one or two stages, how many frames at a time, how many times bigger the result is than the clip. Your own profile is a &lt;name&gt;.v2v.json file next to the LoRA. A clip longer than the LoRA takes at once goes in pieces. Such LoRA don’t go into scenes: there they give a flat picture.</p>')}
${nodeCard('Лица', 'Faces', 'facefix', 'face', [['scene', 'clip', 'the shot clip, from a Scene or «Video → video»'], ['prompt', 'text', 'who is in the frame: the hero’s look in English, from a «Prompt» or typed in the panel']], [['scene', 'clip', 'the clip with its faces fixed, into a Join, a Montage or further on']], '<p>Small, far faces in a shot scene made sharp and steady from frame to frame. About 2 min per 5 s scene, both models loading included. No faces in the clip: a copy of the clip and a note.</p><ul class="nc-opts"><li><b>Which faces</b>By the face’s width in the frame: «far» (the default) are fixed fully up to 7 % of the frame’s width and fade out by 9 %; «very far» 4–6 %, «far and medium» 10–12 %, «all». A large face is left alone: the model draws it worse than it was shot.</li><li><b>Who is in the frame</b>The hero’s look, as the Writer has it. With it the models draw the hero, not someone alike: without a description and with a strong redraw the face became a stranger’s.</li></ul><p class="nc-note">The face is tracked frame by frame (YuNet), a 512×512 square around it. Anchor frames every 16 frames are enhanced by Krea 2 (img2img, denoise 0.3), the whole crop goes through LTX 2.3 with little noise (σ 0.72, 2 steps, the anchors as guides) and is blended back under a soft oval with the colour shifted towards the original.</p>')}
${nodeCard('Кадр', 'Frame', 'ffmpeg', 'crop', [['scene', 'clip', 'the clip, from a Scene or «Video → video»']], [['picture', 'image', 'a frame of the clip, into another Scene’s «start»']], 'A frame from a scene: the last one or at any moment within its length. A continuation doesn’t have to start from the end.')}
${nodeCard('Звук сцены', 'Scene sound', 'ffmpeg', 'volume', [['scene', 'clip', 'the shot scene whose sound to take']], [['track', 'audio', 'the scene’s voice, into the «voice» of the next Scene (ID-LoRA) or the «track» of Music']], 'The sound of a shot scene, by default only the voice (Demucs separates it from music and noise, ~1 min on the GPU). So the hero speaks in the same voice throughout the video.')}
${nodeCard('LoRA', 'LoRA', 'user', 'sliders', [], [['LoRA', 'lora', 'a set with strengths, into the «LoRA» input of a Scene or «Video → video»']], 'A set of LoRA with strengths. The LoRA belong to the graph’s model (H3, LTX or WAN), from its folder. A scene can have several sets, different scenes different ones.')}
</dl>
<h3>Video</h3>
<dl class="node-cards">
${nodeCard('Склейка', 'Join', 'ffmpeg', 'merge', [['scenes', 'clip', 'clips in order, from Scenes and «Video → video», as many as you like']], [['video', 'video', 'the joined video, into Music or an Output']], 'Scenes in order (the order is in the panel on the right). A continuation from its own last frame is joined without repeating the frame. Sound is cut in whole frames together with the picture and isn’t shifted, as in the montage; at a cut, 0.03 s of smoothing prevents clicks. «Check the faces» (on by default): before the join the scenes with heroes on their «faces» are checked against those faces, unlike ones are shot again, up to 2 rounds, the likest take goes into the video. «Make a montage» turns it into the same node with a montage editor.')}
${nodeCard('Монтаж', 'Montage', 'ffmpeg', 'cut', [['scenes', 'clip', 'clips for the montage, from Scenes and «Video → video», as many as you like'], ['track', 'audio', 'optional: a «Song» (on the bars) or a «Track», the sound under the montage'], ['face', 'image', 'optional: the hero’s photo or portrait, for «Check the faces»']], [['video', 'video', 'the edited video, into Music or an Output']], 'A join with an editor, the same one the storyboard has: trimming, splitting (S), copies, speed, transitions, scene takes, sounds from files, undo. «Open montage» in the node panel; the montage is stored in the node, each branch has its own. «Video → video» clips come each as a separate clip, without takes. The track comes from a «Music» node after it or into the «track» input. <b>«On the song’s bars»</b> (the «Join on the bars» after «Expand into scenes»): the clip’s scenes are cut on their own bars, yours in whole beats, a Song on the «track» input: it goes under the video from the bar of the clip’s first scene (later after your intro), the scenes’ sound off, a flash on the way into a loud part, as the «Song → clip» button does. In the montage editor the song shows on the «Music» lane — from the bar and the second of the video it will come in at; it is changed in the «Song» node. <b>«Check the faces»</b>: before the join the scenes with the hero in a close-up or medium shot are checked against the face on the «face» input, as the button does: below 0.3 — another take with a new seed, up to 2 rounds, the likest take goes into the montage, the others stay the scene’s takes (seen in its panel).')}
${nodeCard('Трек', 'Track', 'user', 'music', [], [['track', 'audio', 'an audio file, into Music’s «track» or a Scene’s «voice» (a voice sample, 5–10 s of clean speech is best)']], 'Your audio file: mp3, wav, m4a, flac or ogg, or «Record voice» from the microphone.')}
${nodeCard('Музыка', 'Music', 'ffmpeg', 'mix', [['video', 'video', 'from a Join or a Montage'], ['track', 'audio', 'from a «Track», a «Song» or a «Scene sound»']], [['video', 'video', 'the video with music, into an Output']], 'The track over the video: track and scene sound volume, from which second of the track, fade-in and fade-out. A «Song» plays here from «Track from second», not from its piece — a Montage’s «track» input takes the song’s piece.')}
${nodeCard('Выход', 'Output', 'ffmpeg', 'export', [['video', 'video', 'from a Join, a Montage, a Beat montage or Music']], [], 'The finished file: as shot, 1080p or 4K via RTX, HDR10, 48 frames per second (a 24–30 fps video; a 60 fps beat montage stays as it is). «Phone copy» (up to 10 MB) and the cover are in the output’s panel when they are on. A video with a song or a track (Music, a Montage with a «track», a Beat montage) is levelled to −14 LUFS, as streaming platforms play it; a story’s own sound stays as shot. There can be several outputs, each its own version.')}
</dl>
<h3>On the canvas</h3>
<dl class="node-cards">
${nodeCard('Заметка', 'Note', 'none', 'note', [], [], 'Text on the canvas; it does nothing.')}
${nodeCard('Группа', 'Group', 'none', 'box', [], [], 'A titled frame behind nodes. Drag it by its header and the nodes inside move with it.')}
</dl>` },

  { id: 'actors', group: 'Graph', title: 'Actors: the hero library', html: `
<p>An actor is a hero saved outside any project (the <code>data\\actors</code> folder), so it stays the same person in every video and every episode. Actors are made and edited in the <a href="#/help/library-actors">Library</a>; this is the panel of a «Hero» node on the canvas.</p>
<dl>
<dt data-term="Из библиотеки">From the library</dt><dd><p>The button in the «Hero» node's panel opens the list of actors with their faces. The chosen actor gives the node:</p><ul><li>the look and the outfit (the English text goes into the prompts, the Russian one into the card);</li><li>the hero's picture — the sheet's face, by which Ref2VA holds the face in scenes;</li><li>the kind: a person, an animal, a robot or a creature.</li></ul><p>The node's own fields are not used meanwhile. «Remove the actor» brings them back. If the actor was deleted from the library, the node works from its own fields and says so.</p></dd>
<dt data-term="В библиотеку">To the library</dt><dd>Saves the node's hero as an actor: the look, the outfit, the kind, the voice description and the photo (a copy). The name is the node's title, or the studio asks for one. Afterwards the actor can be picked in any project with «From the library».</dd>
<dt data-term="Лист">The sheet</dt><dd><p>«Draw the sheet» makes two panels on black:</p><ul><li><b>Face</b> — a close-up (512×512);</li><li><b>Full body</b> — front, side and back views (1024×512), in the actor's outfit.</li></ul><p>FLUX.2 Klein draws them from the actor's photo. With no photo, Krea 2 first draws a figure from the look, and it becomes the actor's photo. The drawing goes through the studio's queue like other pictures; the panel shows how many seconds it has run.</p></dd>
<dt data-term="Фото">Photo</dt><dd>The «Photo» button uploads your own photo of the actor. The sheet is drawn from it afterwards: redraw the sheet after changing the photo.</dd>
<dt data-term="Пробы">Tries</dt><dd><p>The «Tries» button tries the actor in other looks:</p><ul><li>pick up to four looks: the face is redrawn in each, twice;</li><li>a click on a try makes it the actor's look and redraws the sheet in it (the studio asks first);</li><li>«Clear the tries» removes them all.</li></ul></dd>
</dl>` },

  { id: 'series', group: 'Graph', title: 'Series and episodes', html: `
<p>A mini-series in the graph: «Series» keeps the bible, «Screenplay» turns an episode's text into shots, one shot per line. A ready-made start is the «Episode» template (the «Templates» window).</p>
<dl>
<dt data-term="Сериал">Series</dt><dd><p>The bible the «Screenplay» reads:</p><ul><li><b>Title</b>, <b>world</b> (where and when), <b>characters</b> (who they are, how they talk);</li><li><b>Look</b> from the list or «Writer decides»: it is set on every shot of the episode; notes on the look in words;</li><li><b>Previously</b> — what happened in earlier episodes.</li></ul><p>Connect «text» to the «series» input of the «Screenplay». One node goes into every episode: copy the previous episode's graph for a new one.</p></dd>
<dt data-term="Сценарий: входы">Screenplay: inputs</dt><dd>«Heroes» — «Hero» nodes (the lines are told apart by their names; a hero can come from the actor library), «idea» — what the episode is about, «series» — the bible. The episode's length in seconds is set in the panel.</dd>
<dt data-term="Сценарий: формат">Screenplay: format</dt><dd><p>The text is a row per line or action:</p><ul><li><b>SCENE 1. Place, time.</b> — a new place (СЦЕНА works too);</li><li><b>NAME (how): line</b> — a hero speaks; the name as on the «Hero» node, ОН and ОНА go by gender; «how» — quiet, whisper, loud, calm, smiling… (an unknown word is kept as it is). The lines are spoken in Russian;</li><li><b>— action</b> — a shot without words.</li></ul>Above the text you see how many lines, actions and shots were found, and a warning for a name with no hero.</dd>
<dt data-term="Написать сценарий">Write the screenplay</dt><dd>The writer writes the episode from the idea, the bible and the heroes, about a minute, only by the button; «Write again» replaces the text. You can type your own.</dd>
<dt data-term="Развернуть в шоты">Expand into shots</dt><dd><p>A Prompt and a Scene for every line and action, a Montage and an Output appear on the right:</p><ul><li>in a shot one speaks, the other listens;</li><li>the heroes' faces go into the Scene's «faces», the speaker first;</li><li>a shot is as long as its words;</li><li>a place and actions written in Russian are translated by the writer first (the translation is kept).</li></ul>Pressing it again replaces its own nodes. Then «Shoot all» in the graph's panel.</dd>
<dt data-term="После серии">After the episode</dt><dd>«Export .srt» — the lines' subtitles. «Add to Previously» appends the episode's summary to the bible.</dd>
</dl>` },

  { id: 'video-models', group: 'Shooting and video', title: 'Video models: H3, LTX, WAN', html: `
<p>The video model is chosen at creation and changed in the storyboard panel («Model») or the graph’s; a scene can have its own («Model» in the scene inspector). All models run on one worker: at the first scene of another model, the previous one unloads and the new one loads, up to half a minute extra.</p>
<div style="overflow-x:auto;margin:6px 0 18px"><table style="border-collapse:collapse;font-size:13.5px;line-height:1.45;min-width:640px">
<thead><tr style="text-align:left;color:var(--text)"><th style="padding:6px 10px 6px 0">Model</th><th style="padding:6px 10px">Good for</th><th style="padding:6px 10px">Sound and voice</th><th style="padding:6px 10px">Scene up to</th><th style="padding:6px 10px">Draft / final, 16:9</th><th style="padding:6px 10px">5 s scene, draft</th><th style="padding:6px 0 6px 10px">LoRA</th></tr></thead>
<tbody style="color:var(--soft)">
<tr style="border-top:1px solid var(--rule)"><td style="padding:6px 10px 6px 0"><b>MiniMax H3</b></td><td style="padding:6px 10px">faces and acting, faces from a photo (Ref2VA)</td><td style="padding:6px 10px">own sound, lines in the video's language</td><td style="padding:6px 10px">15 s</td><td style="padding:6px 10px">960×544 / 1344×768</td><td style="padding:6px 10px">≈ 95 s</td><td style="padding:6px 0 6px 10px"><code>loras\\h3</code></td></tr>
<tr style="border-top:1px solid var(--rule)"><td style="padding:6px 10px 6px 0"><b>LTX 2.5</b></td><td style="padding:6px 10px">fast scenes with sound; «arrive at a frame»</td><td style="padding:6px 10px">own sound, lines</td><td style="padding:6px 10px">10 s</td><td style="padding:6px 10px">1024×576 / 1280×704</td><td style="padding:6px 10px">≈ 29 s</td><td style="padding:6px 0 6px 10px"><code>loras\\ltx25</code></td></tr>
<tr style="border-top:1px solid var(--rule)"><td style="padding:6px 10px 6px 0"><b>LTX 2.3</b></td><td style="padding:6px 10px">clips: shoots to your track, heroes sing; a hero’s voice from a sample (ID-LoRA); «arrive at a frame»</td><td style="padding:6px 10px">own sound, lines</td><td style="padding:6px 10px">10 s</td><td style="padding:6px 10px">1024×576 / 1280×704</td><td style="padding:6px 10px">≈ 32 s</td><td style="padding:6px 0 6px 10px"><code>ltx\\loras</code>, <code>ltx\\ic-loras</code></td></tr>
<tr style="border-top:1px solid var(--rule)"><td style="padding:6px 10px 6px 0"><b>WAN 2.2 5B</b></td><td style="padding:6px 10px">picture only; Apache-2.0 license, fine for commercial use too</td><td style="padding:6px 10px">none</td><td style="padding:6px 10px">5 s</td><td style="padding:6px 10px">960×544 / 1280×704</td><td style="padding:6px 10px">≈ 120 s</td><td style="padding:6px 0 6px 10px"><code>loras\\wan5b</code></td></tr>
<tr style="border-top:1px solid var(--rule)"><td style="padding:6px 10px 6px 0"><b>WAN 2.2 5B · FastWan</b></td><td style="padding:6px 10px">the same as WAN, several times faster: 8 steps instead of 20</td><td style="padding:6px 10px">none</td><td style="padding:6px 10px">5 s</td><td style="padding:6px 10px">960×544 / 1280×704</td><td style="padding:6px 10px">≈ 40 s</td><td style="padding:6px 0 6px 10px">same as WAN</td></tr>
</tbody></table>
<p class="note">Times are measured on an RTX 4080 with the model already in memory; «Settings» shows this machine’s measurements. The LoRA folders are in <code>models\\loras</code> and are changed there too. In the storyboard, scenes are 5 s each, 10 s on LTX.</p></div>
<dl>
<dt data-term="LTX: две стадии">LTX: two stages</dt><dd>LTX 2.5 and 2.3 shoot at half size, then upscale the latent twice. They don’t keep faces from a photo: the face is held by words and the start frame.</dd>
<dt data-term="WAN без звука">WAN without sound</dt><dd>Lines won’t be heard; the video’s only sound is your track. Silence goes into clips without a track, so the join and the montage work as usual.</dd>
<dt data-term="Промт под модель">Prompt per model</dt><dd>The storyboard keeps the H3 prompt, while LTX and WAN get their own, built from the same scene fields following their model’s guide. LTX: one paragraph in the present tense — style, place, who is there, the action from start to finish, camera, sound with lines. WAN: who, where, motion, camera, style, no sound; for a continuation and a scene from a photo, only motion and camera. In the inspector you see this under «Prompt for the model, EN»: «LTX 2.5 will get…». LTX and WAN get a scene’s own prompt reworked: without H3 marks, the timeline as one paragraph, without the tail about lettering, and for WAN without lines and sound. Switching models doesn’t spoil the storyboard: switch back to H3 and what H3 shot comes from the cache.</dd>
<dt data-term="Кэш">Cache</dt><dd>Each model has its own scene keys: what one model shot isn’t mixed up with another. H3’s keys are the same as before the other models appeared.</dd>
<dt data-term="Веса">Weights</dt><dd>«Settings» → the model’s section: which files are needed, where they are, where to download them. Without weights, a model is marked «no weights» in the list.</dd>
</dl>` },

  { id: 'shoot', group: 'Shooting and video', title: 'Quality, LoRA, music, output', html: `
<dl>
<dt data-term="Модель">Model</dt><dd>Picked in the video's line at the top (or on the «Shooting» step): H3, LTX 2.5, LTX 2.3, WAN 2.2 5B or WAN 2.2 5B · FastWan. Under the list: what the model won’t do with this storyboard (lines, faces from a photo, sound). Switching models reshoots the scenes; what another model shot stays in the cache. Details in the «Video models» section.</dd>
<dt data-term="Снимать под трек">Shoot to the track</dt><dd>LTX 2.3 only, when your own track is loaded. Each scene gets the piece of the track from where it sits in the video and is shot to it: motion to the music, lips to the song’s vocals. The video’s sound is the track itself. Editing the track or its start reshoots the scenes. The pieces are counted from the storyboard: if you reorder, trim or speed up scenes in the montage, the picture and the song will drift apart.</dd>
<dt data-term="Качество">Quality</dt><dd><b>Draft</b> is smaller and faster, <b>Final</b> is bigger and noticeably more detailed. Size and time differ per model (the table in <a href="#/help/video-models">«Video models»</a>): on H3 the draft is 960×544, about 1.5 min per 5 s scene, the final 1344×768, about 4.5 min; on LTX the final at 1280×704 takes about a minute. The final is shot with the same seeds, so the scenes are the same, only sharper. Handy: first a draft, fix things, then the final.</dd>
<dt data-term="LoRA">LoRA</dt><dd>Fine-tunes of the video model; each model has its own folder inside the models folder: H3 <code>loras\\h3</code>, LTX 2.3 <code>loras\\ltx23</code>, LTX 2.5 <code>loras\\ltx25</code>, WAN and FastWan share <code>loras\\wan5b</code>, Krea 2 <code>loras\\krea2</code> (the folders are changed in «Settings»). Put a .safetensors into the folder and the LoRA shows up in the list by itself. «+ from library» shows the video model’s LoRA, the slider is the strength, × removes it. 0.6–1 is usually enough; higher, and the LoRA’s style overrides the prompt. Changing a LoRA or its strength reshoots the whole video. If you switch the video model, the other model’s LoRA stay in the list but don’t act (a yellow line), and scenes with their own model (a clip) take only their own.</dd>
<dt data-term="LoRA картинок">Picture LoRA</dt><dd>Next to the drawing buttons — a «LoRA» line: the picked LoRA as chips, the chip's fill is the strength (drag along it or ← →, × — remove) and «+ add» with the library's list: at the hero (under «What to change»), at the places and at a scene's first frame (the «Start» tab); the same LoRA are in the shooting panel too, under the video's LoRA. «Portraits and places (Krea 2)» — Krea 2 draws the hero's tries and portrait and the places' pictures with them; «Scene frames (FLUX.2 Klein)» — FLUX.2 Klein draws the scenes' first frames («Draw a frame», «Redraw the frame», «Draw frames for all scenes») and adjusts the hero's features with them. Krea LoRA live in <code>loras\\krea2</code>, FLUX.2 LoRA in <code>loras\\flux2</code>. What is drawn already doesn't change — draw it again. When a video is created all of it is in the «LoRA» card under «Model» («Clip from a song», «Writer»): folded, it shows what is picked («Video: none», «Portraits: …», «Scene frames: …»); open, three rows: the video (the video model's LoRA, every scene), the portraits (Krea 2: heroes, places), the scene frames (FLUX.2 Klein). A row of pictures not drawn after the script dims; its picks stay.</dd>
<dt data-term="Музыка">Music</dt><dd>Your own track for the whole video: mp3, wav, m4a, flac or ogg goes on as one track after the join.
<br><b>Track volume</b>: 0–150 %. <b>Scene sound</b>: how much of the scenes’ sound to keep under the music (at 30 % steps and wind are audible). <b>Start track at</b>: from which second. <b>Fade out at the end</b>: a smooth exit.
<br>Changing the track or the levels doesn’t reshoot scenes: the button becomes «Mix the music», which takes seconds. The exception is «Shoot to the track»: there, editing the track or its start reshoots the scenes.</dd>
<dt data-term="В сценах без музыки">No music in scenes</dt><dd>The model stops composing music in every scene and makes only sounds, so they don’t clash with your track. It changes the prompts, so the scenes will be reshot.</dd>
<dt data-term="Выход">Output</dt><dd><b>As shot</b>: no upscaling. <b>1080p</b> and <b>4K</b>: NVIDIA RTX Video upscaling after the join, ~10–15 s per 30 s of video.
<br><b>HDR10</b>: RTX TrueHDR, for watching on an HDR screen; on a regular one it looks washed out.
<br><b>48 frames per second</b>: RIFE draws in-between frames, motion gets smoother; frames aren’t blended at the cuts to new scenes.
<br>Changing the output doesn’t reshoot scenes: the button becomes «Rebuild».</dd>
<dt data-term="Главная кнопка">Main button</dt><dd>The video screen's button: «Shoot video», «Reshoot the stale», «Open the video» and others by the situation (the <a href="#/help/video">«The video's screen»</a> section).</dd>
</dl>` },

  { id: 'cache', group: 'Shooting and video', title: 'Cache and time', html: `
<p>Each shot scene is kept in <code>projects/&lt;video&gt;/scenes</code> under a key made of everything that defines it: the prompt (the one the model will get), seed, size, length, model, LoRA, the start and last frame, the photo for Ref2VA, the voice sample, the piece of the track with «Shoot to the track». If nothing changed, the scene comes from the cache instantly.</p>
<dl>
<dt data-term="Переснимается">Reshot</dt><dd>An edited scene and the continuations after it (their start frame is now different). The whole video, when you change the model, quality, frame, LoRA, Ref2VA, style or the hero’s look.</dd>
<dt data-term="Не переснимается">Not reshot</dt><dd>Music and output (1080p, 4K, HDR10, 48 fps): only mixing and processing, seconds. Except with «Shoot to the track»: there, editing the track reshoots the scenes.</dd>
<dt data-term="Оценка времени">Time estimate</dt><dd>From the latest shoots on this machine, counting the cache, model loading, the join, music and output.</dd>
</dl>` },

  { id: 'video', group: 'Shooting and video', title: "The video's screen: six steps", html: `
<p>A video has one screen: the name and the line of settings on top, the ribbon of six steps under them, the panel of the chosen step below.</p>
<dl>
<dt data-term="Строка ролика">The video's line</dt><dd>Format, length, look, model, quality. A change that makes shot work stale first shows «what gets reshot» and the time. The length comes from the scenes. «Branch» is here too — a copy of the video to try something else.</dd>
<dt data-term="Лента шагов">Ribbon of steps</dt><dd><p><b>Script → Cast → Places → Frames → Shooting → Montage</b>. A step shows a short fact and its state:</p><ul>
<li>done, going on, waits for you, not yet;</li>
<li>out of date — an edit earlier in the ribbon touched this step;</li>
<li>not needed — e.g. «Places» in a video with no places.</li></ul></dd>
<dt data-term="Останавливаться">Stop</dt><dd>«never», «at key steps», «at every step» — how the next «Continue» or «Next» goes.</dd>
<dt data-term="Главная кнопка">Main button</dt><dd>One, by the situation: «Stop», «Next», «Shoot», «Continue», «Reshoot these», update or reshoot what is out of date, redraw the frames, open a step or open the video.</dd>
<dt data-term="Шаг «Сценарий»">The «Script» step</dt><dd><p>Scenes as sentences: <b>Who · Where · What happens · How it is shot</b>. Every word can be clicked and changed.</p><ul>
<li>«Write the prompt myself» — your own wording for the model, the scene is marked «own prompt»;</li>
<li>«in detail» opens the scene on a whole page;</li>
<li>«Show: grid» — cards, a frame, the script as text and <a href="#/help/graph">the graph</a>.</li></ul></dd>
<dt data-term="Шаг «Состав»">The «Cast» step</dt><dd>The heroes: portrait, tries, description, voice (the <a href="#/help/look">«Heroes»</a> section).</dd>
<dt data-term="Шаг «Места»">The «Places» step</dt><dd>Pictures of the places, in which the frames are then drawn.</dd>
<dt data-term="Шаг «Кадры»">The «Frames» step</dt><dd><p>All first frames side by side:</p><ul>
<li>a continuation scene needs no frame;</li>
<li>marks «not like the hero» and «stale»;</li>
<li>redraw the stale ones in one job.</li></ul></dd>
<dt data-term="Шаг «Съёмка»">The «Shooting» step</dt><dd>The shoot settings (<a href="#/help/shoot">«Quality, LoRA, music, output»</a>) and the progress by scene. The model, quality and format change in the video's line at the top.</dd>
<dt data-term="Плеер">Player</dt><dd>On the «Shooting» step: during the work — the last ready scene, then the whole video. A click on a scene below plays it.</dd>
<dt data-term="Полоса сцен">Scene strip</dt><dd>«from cache», «87 s» — how long it took, «step 5/8» with a percentage, «waiting for frame» — a continuation waits for the previous scene, «put off» — after a stop.</dd>
<dt data-term="Остановить после текущей сцены">Stop after the current scene</dt><dd>The current scene finishes and is saved, the rest wait for the next run.</dd>
<dt data-term="Остановить сразу">Stop now</dt><dd>Breaks the shoot; the current scene is lost.</dd>
<dt data-term="Если видео-воркер упал">If the video worker crashed</dt><dd>The local worker can die mid-scene when it holds nearly all the memory. The studio restarts it, shoots that scene again and the shoot goes on. Two crashes in a row stop the shoot; what is shot stays.</dd>
<dt data-term="Если сцена не снялась">If a scene could not be shot</dt><dd><p>The others are shot anyway and the video is built:</p><ul>
<li>the screen says «79 of 82 shot», which scenes are missing and why;</li>
<li>scenes that continue them are skipped too;</li>
<li>in a clip a still frame stands in their place, so the song keeps its time;</li>
<li>«Reshoot these» shoots only them.</li></ul></dd>
<dt data-term="Шаг «Монтаж»">The «Montage» step</dt><dd><p>The finished video and what to do with it:</p><ul>
<li>«Download MP4», «Open folder»;</li>
<li>«Open the montage» — trimming, transitions, sounds (the <a href="#/help/edit">«Montage»</a> section);</li>
<li>«Open on the canvas» — the same video as nodes;</li>
<li>«Send to another tool» — to the idea or to the Lab;</li>
<li>shoot a draft or the final: the same scenes with the same seeds in another quality.</li></ul></dd>
<dt data-term="Другие экраны">Other screens of a video</dt><dd><ul>
<li><a href="#/help/storyboard">«Storyboard»</a> — from the «Frames» step;</li>
<li><a href="#/help/review">«Review»</a> — from «Shooting» or «Montage»;</li>
<li><a href="#/help/release">«Release»</a> — from «Montage»;</li>
<li>on the «Frames» step, PNG and PDF download the storyboard sheet: frame, number, time, camera and words.</li></ul></dd>
</dl>` },

  { id: 'review', group: 'Shooting and video', title: 'Review', html: `
<p class="lead">Every shot scene in one go, from the keyboard: take, reshoot or remove.</p>
<dl>
<dt data-term="Как открыть">How to open it</dt><dd>The «Review» button on the «Shooting» or «Montage» step.</dd>
<dt data-term="Отметки">Marks</dt><dd><ul>
<li><b>Take</b> (<kbd>1</kbd>) — this take goes into the video;</li>
<li><b>Reshoot</b> (<kbd>2</kbd>) — the marked scenes are shot by one button, with its time; the scenes that continue them are shot too;</li>
<li><b>Remove</b> (<kbd>3</kbd>) — the scene leaves the video, its files stay.</li></ul></dd>
<dt data-term="Дубли">Takes</dt><dd><ul>
<li><kbd>↑</kbd> <kbd>↓</kbd> — another take;</li>
<li>«Compare takes» (<kbd>V</kbd>) — up to four takes on one clock, as a grid or a wipe.</li></ul></dd>
<dt data-term="Замечания">Notes</dt><dd><ul>
<li><kbd>C</kbd> — a note at this second;</li>
<li>the writer can rewrite the scene by the notes, then it is shot again.</li></ul></dd>
<dt data-term="Клавиши">Keys</dt><dd>Space — play, <kbd>J</kbd> <kbd>K</kbd> <kbd>L</kbd> — back, stop, forward, <kbd>,</kbd> <kbd>.</kbd> — one frame, <kbd>←</kbd> <kbd>→</kbd> — scenes, <kbd>M</kbd> — sound, <kbd>Z</kbd> — undo the mark, <kbd>?</kbd> — all keys.</dd>
</dl>` },

  { id: 'release', group: 'Shooting and video', title: 'Release', html: `
<p class="lead">The files and words for posting a finished video. The studio uploads nothing.</p>
<dl>
<dt data-term="Как открыть">How to open it</dt><dd>The «Release» button on the «Montage» step, in an «Output» node's panel on the canvas, or from the queue.</dd>
<dt data-term="Безопасные зоны">Safe zones</dt><dd>Over the player: where TikTok, Reels and Shorts cover the frame with their buttons and caption. The zones are approximate and made for 9:16.</dd>
<dt data-term="Обложка">Cover</dt><dd>Pick a frame with the slider or from the hints and save it as a PNG.</dd>
<dt data-term="Текст для поста">Words of the post</dt><dd><ul>
<li>title, description and hashtags — write them yourself or press «Suggest» and the writer does;</li>
<li>copy one field or all.</li></ul></dd>
<dt data-term="Файлы">Files</dt><dd><ul>
<li>the finished video;</li>
<li>a copy evened to about −14 LUFS, the picture unchanged;</li>
<li>a phone copy no larger than the size you set (30 MB by default).</li></ul></dd>
<dt data-term="Что ещё нужно">What is still missing</dt><dd>A list to check before posting. If the video is made again, the cover, the words and the copies are marked stale.</dd>
</dl>` },

  { id: 'library', group: 'Library', title: 'Library', html: `
<p>Everything that goes from video to video. The «Library» button in the header.</p>
<dl>
<dt data-term="Разделы">Sections</dt><dd><ul>
<li><b>Videos</b> — all your videos and canvases;</li>
<li><b>Songs</b> — uploaded songs: whether there are words and in how many videos the song is;</li>
<li><b>Actors</b> — <a href="#/help/library-actors">heroes with a face</a>;</li>
<li><b>Items</b> — <a href="#/help/items">clothes and things</a>;</li>
<li><b>LoRA</b> — <a href="#/help/lora-catalog">the catalogue</a>;</li>
<li><b>Looks</b> — <a href="#/help/looks">your looks</a>.</li></ul></dd>
<dt data-term="Ролики">Videos</dt><dd><p>A gallery: cover, name, length.</p><ul>
<li>«All», «Storyboards», «Clips», «Canvases»;</li>
<li>search by name, tags and category; «Filters»: models, frame, state, order;</li>
<li>a state badge on the card: the writer writes, shooting, check 2, not shot, ready;</li>
<li>the strip under the still — the models that shot the video;</li>
<li>under a card — the star (favourites), «⋯» and the trash.</li></ul></dd>
<dt data-term="Порядок в роликах">Order among videos</dt><dd><p>All of it is in the column under «Videos» (on a phone — above the gallery):</p><ul>
<li><b>Favourites</b> — videos with a star;</li>
<li><b>Categories</b> — like folders: one per video or none, in your order;</li>
<li><b>Tags</b> — free labels, up to 12 a video; the search finds them and there is a «Tag» filter;</li>
<li><b>Playlists</b> — your own order (drag, or «Up» and «Down»), «Play all» plays the finished ones;</li>
<li><b>Select</b> — organise several videos at once: <kbd>Shift</kbd> picks a range, <kbd>Ctrl</kbd> <kbd>A</kbd> all shown, <kbd>Esc</kbd> leaves;</li>
<li><b>Trash</b> — «Move to trash» asks nothing and offers «Restore», the files stay; «Delete for good» sends the folder to the Windows Recycle Bin.</li></ul></dd>
</dl>` },

  { id: 'library-actors', group: 'Library', title: 'Actors', html: `
<p>An actor is a face, looks, clothes and a voice, the same in different videos.</p>
<dl>
<dt data-term="Стена актёров">The wall of actors</dt><dd>Cards of all actors. The marks «no photo», «no sheet», «no voice» say what is missing. «New actor» — one photo is enough.</dd>
<dt data-term="Фото актёра">The actor's photo</dt><dd><p>The face must be visible. Three sources:</p><ul>
<li>upload a file (a photo, a frame from a video, a drawing) and crop it;</li>
<li>«Draw it from a description» — by the «Look» field, about 20 s;</li>
<li>«take a hero from a video».</li></ul></dd>
<dt data-term="Поля">Fields</dt><dd><ul>
<li><b>The actor's name</b> — needed to save;</li>
<li><b>Look</b>, <b>Outfit</b>, <b>Voice</b> — optional, in your language; «English for the model» below;</li>
<li>the character <b>LoRA</b> from the <a href="#/help/lora-catalog">catalogue</a>.</li></ul></dd>
<dt data-term="Лист актёра">The actor's sheet</dt><dd>The face and figure from three sides, «Draw · about 40 s». By it the studio keeps the actor the same. You may skip it: the studio draws it itself before the first shoot.</dd>
<dt data-term="Пробы в других видах">Tries in other looks</dt><dd>The same hero in other looks: up to four looks, two tries each. «Take» makes a try the actor's photo.</dd>
<dt data-term="Карточка актёра">Actor card</dt><dd>What the actor brings into a video, «Shoot a video: …», «Edit», «Delete».</dd>
</dl>` },

  { id: 'items', group: 'Library', title: 'Items', html: `
<p>A thing with a photo that the studio takes into the shot: clothes or an object.</p>
<dl>
<dt data-term="Новый предмет">New item</dt><dd><ul>
<li><b>Name</b> and «What is it»;</li>
<li><b>What it looks like</b> — colour, material, shape; «Translate» gives the English description for the model;</li>
<li><b>The item's photo</b> — png, jpg or webp up to 30 MB, better on a plain background; or «Draw it from a description» (Krea 2, about 20 seconds).</li></ul>
<p>A photo can simply be dragged onto the wall of items.</p></dd>
<dt data-term="Что делает предмет">What an item does</dt><dd><ul>
<li>clothes are put on the hero;</li>
<li>an object (a guitar, a cup) appears in the shot where it belongs;</li>
<li>on the canvas — the «Item» node: its photo goes into a Picture's «references».</li></ul></dd>
<dt data-term="Как взять в ролик">Taking it into a video</dt><dd>The «Item» button on the home page or «@» in the field; from the card — «Shoot a video with it».</dd>
</dl>` },

  { id: 'lora-catalog', group: 'Library', title: 'LoRA catalogue', html: `
<p>Library → «LoRA»: what lies in the model folders and where to offer it. The studio copies no files.</p>
<dl>
<dt data-term="Добавить">Add</dt><dd>Put a .safetensors into a model's folder («Open folder») and press «Re-read»: the model is told by itself, the trigger is read from the file.</dd>
<dt data-term="Не разобраны">Not sorted</dt><dd>Files with no type and trigger. Give them a type and trigger — and the LoRA is offered where it is needed.</dd>
<dt data-term="Запись LoRA">A LoRA's record</dt><dd><ul>
<li><b>Name</b>;</li>
<li><b>Type</b>: style — in the look, character — at an actor, motion — in a scene, other;</li>
<li><b>Trigger</b> — the studio inserts it, or you insert it yourself;</li>
<li><b>Strength</b> — one scale everywhere, taken when the LoRA is added;</li>
<li><b>Attach</b> — to my look (style) or to an actor (character).</li></ul></dd>
<dt data-term="Убрать из каталога">Remove from the catalogue</dt><dd>The file stays in its folder, the LoRA becomes «not sorted».</dd>
<dt data-term="Сила">Strength</dt><dd>A slider or chip — 0–1.5. An exact number from −5 to 5 — in the field or by a double click on the chip (some LoRAs need a minus or more than 1.5).</dd>
<dt data-term="LoRA в этом ролике">LoRA in this video</dt><dd>On the «Shooting» step: what is at work and where it came from (from the look, from the actor, by hand), plus the catalogue.</dd>
</dl>` },

  { id: 'looks', group: 'Library', title: 'Looks', html: `
<p>Library → «Looks»: your looks — a ready look plus your words and a style LoRA.</p>
<dl>
<dt data-term="Новый вид">New look</dt><dd><ul>
<li><b>Name</b>;</li>
<li><b>Base</b> — one of the ready looks;</li>
<li><b>Own words</b> — e.g. «soft back light, warm shadows»;</li>
<li><b>Style LoRA</b> — optional.</li></ul></dd>
<dt data-term="Действия">Actions</dt><dd>«Shoot in this look», «Edit», «Attach a LoRA», «Delete». Videos shot in a deleted look keep their copy. «My look based on it» starts a new one from a ready look.</dd>
</dl>` },

  { id: 'lab', group: 'Tools', title: 'Lab', html: `
<p>The <code>/lab</code> page: one scene by hand, without a storyboard. Handy for trying prompts, start frames, LoRA and models.</p>
<dl>
<dt data-term="Модель">Model</dt><dd>The button with the model’s name above the frame on the right: who shoots the take — H3, LTX 2.5, LTX 2.3, WAN 2.2 5B or FastWan. The prompt goes out as written: to H3 word for word, to LTX and WAN without H3 marks (the «How to write a prompt» section). The model determines the size, the length (no longer than its limit) and the LoRA list. The model is labeled on the take.</dd>
<dt data-term="Снять на всех моделях — сравнить">Shoot on all models — compare</dt><dd>A button under «Shoot»: the same prompt and seed, one take on each model whose weights are present. Each model loads in turn, so this takes a few minutes.</dd>
<dt data-term="Промт сцены">Scene prompt</dt><dd>Two switches above the prompt. Language: <b>English</b> is the prompt that goes to the model; <b>Русский</b> (or your texts' language) is the same scene in your language, for translation. English is always what gets shot. View: <b>Fields</b>, the scene in parts, and the prompt builds itself; <b>Text</b>, the whole prompt as your own text. «Preset ▾» fills the fields or inserts text in the language of the open tab.</dd>
<dt data-term="Поля и текст">Fields and text</dt><dd><b>Fields</b>: style, place, camera, what happens second by second, sound and two tail checkboxes; they build an H3-format prompt (you see it in the collapsed «Prompt for …» under the fields). The timeline counts itself, and actions and lines go one per row, so timeline mistakes have nowhere to come from. <b>Text</b>: one big text with markup, as before, for those who write the prompt themselves or edit the built one («Edit as text»). Going from text to fields splits the text into parts; a paragraph without a label goes into «Place», and the page will say so.</dd>
<dt data-term="Стиль">Style</dt><dd>What kind of film it is: live action or animation, light, color, lens. One sentence; in the English prompt, the first paragraph without a label.</dd>
<dt data-term="Место">Place</dt><dd>Where and when, who is there and what they look like: a room or a street, time of day, weather, people with age, hair and clothes. Becomes the <code>Scene:</code> line.</dd>
<dt data-term="Камера">Camera</dt><dd>Shot size and movement from the lists, the same words as in the storyboard; the field below adds your own words («face clearly visible»). Together they become the <code>Camera:</code> line.</dd>
<dt data-term="Что происходит">What happens</dt><dd>Actions one per row, up to six. The time on the left counts itself: the actions split the scene’s length evenly, three actions in 5 s get 2, 2 and 1, as in the storyboard. To make an action last longer, enter the seconds in the field on the right; empty means an even share with the rest. A hero’s line goes in quotes in the same row, and the row gets a pink mark on the left; on the English layer it must be preceded by <code>in Russian:</code> (or your language), which the translation adds by itself.</dd>
<dt data-term="Звук">Sound</dt><dd>What is heard throughout the scene: the sounds of the place and actions, music by instruments and tempo, or «no music». Becomes the <code>Audio:</code> line. The sound of a single event is better written into its action row.</dd>
<dt data-term="Промт для модели">Prompt for the model</dt><dd>A collapsed block under the fields, named after the model — «Prompt for H3», «Prompt for LTX 2.5»: the text built from the fields. LTX and WAN get it without H3 marks. «Edit as text» switches to «Text» mode, where you can rewrite it entirely.</dd>
<dt data-term="Проверка промта">Prompt check</dt><dd>Yellow lines under the field: what’s worth fixing before shooting, each with a button that does it:
<br>unfilled «...»: «Go to»; the timeline is longer or shorter than the scene: «Scene 8 s» or «Fit the timeline» (the times in brackets are recalculated); no timeline: «Add»; non-English words outside quotes, several actions joined by then in one row, walking with no direction toward the camera, lettering in the frame: «Show»; there is a start frame but no «Continue seamlessly from &lt;Picture 1&gt;.» line: «Add line», and the other way round.
<br>These are hints, not a ban: you can shoot as is. Only with unfilled «...» will the program ask again.</dd>
<dt data-term="Заготовка">Preset</dt><dd>The «Preset ▾» menu: 16 whole prompts for common scenes; they are inserted in the language of the open tab, and the scene length is set to fit their timeline:
<br><b>Basics</b>: all parts empty, a hero in the frame, a continuation from a frame (needs a start frame).
<br><b>Speech</b>: a line to the camera, a dialogue of two, a voice-over.
<br><b>People and motion</b>: walks toward the camera, three in the frame, a dance for a clip.
<br><b>Sounds and music</b>: an explosion and effects, a musician in the frame, music off screen.
<br><b>No people</b>: nature, an object in close-up.
<br><b>Style</b>: 3D cartoon, old film.
<br>Change the hero, place and actions to suit you. «A line to the camera» is tested in Remiqora Video; the rest are written following the MiniMax guide, so shoot 2–3 takes each. While there are no takes, the same presets sit on the right, in place of the monitor.</dd>
<dt data-term="Перевести на английский">Translate to English</dt><dd>On the «Русский» tab. The Writer (the model chosen on the «Settings» page) translates the text into an English prompt by the H3 formula: splits it into parts, sets the times <code>[0s-2s]</code> over the scene’s length, keeps lines in quotes as written and adds <code>in Russian:</code> (or your language), so the hero says them in it. The translation opens on the English tab: check it before shooting. The source text stays; if you changed it, a yellow dot appears on the tab — translate again.
<br>Translation takes 10–30 s and runs in the shared GPU queue. The Writer and the video model don’t fit in memory together, so the video model is unloaded for that time, and the next take loads it again (up to half a minute extra). A small model can make mistakes in translation; that’s what the check is for.</dd>
<dt data-term="Как писать промт">How to write a prompt</dt><dd>With examples and ready prompts: the <a href="#/help/prompt">«How to write a prompt»</a> section and the ones after it.</dd>
<dt data-term="Развернуть">Expand</dt><dd>The arrows button at the right above the prompt: the prompt opens across the whole Lab, your language and English side by side, each with its own parts and check. There, too, are «Shoot scene» and a summary of what will be shot. «Collapse» or Esc returns the prompt to the panel.
<br>You can also just make the left panel wider: drag its right edge (or click the edge and press <kbd>←</kbd> <kbd>→</kbd>); a double click on the edge restores the previous width. The width is remembered.</dd>
<dt data-term="Разметка">Markup</dt><dd>A checkbox above the prompt. Each part is labeled in the interface's language above its paragraph («Место: где, когда, кто», «Таймлайн: что по секундам»), the labels <code>Scene:</code>, <code>Camera:</code>, <code>Audio:</code> are in the parts’ colors, times <code>[0s-2s]</code> in green, lines in quotes in pink, <code>&lt;Picture 1&gt;</code> in blue, and «...» still to be filled in purple. Non-English words outside quotes get a red wavy underline: the model understands them worse, so translate them, and put a hero’s line in quotes. The labels are visible only to you; only the prompt goes to the model. Uncheck it and the field becomes a plain one.</dd>
<dt data-term="Части промта">Prompt parts</dt><dd>The line under the prompt: Style, Place, Camera, Timeline, Sound, Tail, in the same colors as in the prompt breakdown at the start of the help. One with a dot means the part is there; a click selects it. A dashed one with a plus means the part is missing; a click inserts its template in its place, with the «...» in it left selected so you can type right away.</dd>
<dt data-term="Стартовый кадр">Start frame</dt><dd>The picture the scene starts from: the model brings it to life and continues it. Drag a file (png, jpg, webp) into the frame on the right or click «Start frame» above it; even easier, «Continue from the last frame» under a finished take. With a frame, write <code>Continue seamlessly from &lt;Picture 1&gt;.</code> as the prompt’s first line.
<br>«Describe the person»: the Writer looks at the frame and describes the look in English (~10 s, the GPU is busy for that time); «Insert into prompt» puts the description where the cursor is. «Remove frame»: the scene is shot from text again.</dd>
<dt data-term="Длина">Length</dt><dd>On the right under the frame: 3, 5, 8 or 10 seconds; any from 1 to 15 s in 0.5 steps in the «other» field next to them. Left of the length is the scene’s ruler with the prompt’s timeline lines on it: you see what happens when and whether something runs past the end (that piece is red); a click on a piece selects its line in the prompt. No longer than the model shoots: LTX 10 s, WAN 5 s (longer buttons are hidden). H3 was trained on scenes from 5 to 15 seconds; shorter can be shot, but it’s outside what it’s used to. Under the length: how many frames you’ll get; the models shoot 24 frames per second and round the length up to their frame grid. The longer the scene, the longer the shoot; the estimate is under the «Shoot» button.</dd>
<dt data-term="Формат">Format</dt><dd>Above the frame: its shape, 16:9 horizontal, 9:16 for a phone, 1:1 square and others. The frame takes that shape at once; in its corner is the size in pixels, which differs per model. «Like the frame» takes the start frame’s shape, so it isn’t cropped.</dd>
<dt data-term="Качество">Quality</dt><dd><b>Draft</b>: smaller and faster, for searching for the prompt. <b>Final</b>: bigger and more detailed, 2–3 times longer. Hover a button: the size and time for 5 seconds with the selected model on this machine. The same seed in the final gives the same scene, only sharper.</dd>
<dt data-term="LoRA">LoRA</dt><dd>Fine-tunes of the model you shoot with (H3, LTX or WAN; FastWan uses WAN’s LoRA): style, character, motion. «Add» opens the list from that model’s folder, with search. The slider is the strength (usually 0.6–1; higher, and the LoRA overrides the prompt), ↺ resets it to 0.8, × turns it off. A yellow label means it may not suit the model (on LTX 2.3, LoRA from LTX-2 19B are marked this way). If a LoRA has a trigger word, put it in the prompt.</dd>
<dt data-term="Сид">Seed</dt><dd>A field above the frame. A number that drives the randomness: the same prompt with the same seed gives the same take. Empty means a new one every time. To see what a prompt edit does, keep the seed the same.</dd>
<dt data-term="Сколько дублей">How many takes</dt><dd>The number to the left of «Shoot»: how many takes to shoot in a row, each with a seed 1 higher. Handy for picking the best of several.</dd>
<dt data-term="Дубли">Takes</dt><dd>On the right under the frame, by prompt: each group shows what happens in the scene, with the takes and their seeds below. Hover and a take plays without sound; a click plays it in the frame. A running shoot shows up in its group with its step.</dd>
<dt data-term="Под дублем">Under a take</dt><dd>«Continue from the last frame» makes it the start for the next scene; «Repeat settings» (new seed) or «Repeat with seed», to change the prompt and see only its difference; «Download», «Delete» (to the Windows Recycle Bin).</dd>
<dt data-term="Остановить">Stop</dt><dd>In the status bar while a take is shooting: stops only the Lab’s takes; the studio’s video keeps shooting.</dd>
</dl>` },

  { id: 'search', group: 'Tools', title: 'Search', html: `
<p>The «Search» button in the header or <kbd>Ctrl</kbd> <kbd>K</kbd> (on any keyboard layout).</p>
<dl>
<dt data-term="Что находит">What it finds</dt><dd><ul>
<li>videos, actors, items, LoRAs, songs and sections of the app;</li>
<li>with nothing typed — the recent videos.</li></ul></dd>
<dt data-term="Команды">Commands</dt><dd>In the same place, found by English and Russian words:<ul>
<li>go to: Library sections, settings, help, the trash; the steps and scenes of the open video;</li>
<li>create: a video, a canvas, a canvas from a template, an actor, an item;</li>
<li>open the journal and the queue, free the video memory, switch the language;</li>
<li>the list of hotkeys.</li></ul>
No command deletes anything or starts long work on the video card.</dd>
<dt data-term="Клавиши">Keys</dt><dd><kbd>↑</kbd> <kbd>↓</kbd> — choose, <kbd>Enter</kbd> — open, <kbd>Esc</kbd> — close. Up to six rows in a group, then open the section.</dd>
</dl>` },

  { id: 'queue', group: 'Tools', title: 'Queue and history', html: `
<p>A click on the status line opens the panel of jobs.</p>
<dl>
<dt data-term="Сейчас">Now</dt><dd>The running job: step, share, time left, «Stop».</dd>
<dt data-term="Ждут">Waiting</dt><dd>The queue in order. «To the front» makes a job the next one; beside it, remove from the queue.</dd>
<dt data-term="Недавние">Recent</dt><dd>The last 50 jobs: how long they took and the error text. «Open» leads to the result, «Retry» runs a failed or cancelled one again.</dd>
<dt data-term="Панель и уведомления">Panel and notifications</dt><dd><ul>
<li>open the panel on a new run;</li>
<li>notify when a job ends — the notification comes only while the tab is hidden; the browser asks for permission.</li></ul></dd>
<dt data-term="Журнал">Journal</dt><dd>The «Journal» button in this panel or a command in the search: everything the studio did, after a restart too.<ul>
<li>finished, failed and stopped;</li>
<li>how long it took and a link to the result;</li>
<li>filters by outcome and kind of work.</li></ul></dd>
<dt data-term="Пока вас не было">While you were away</dt><dd>A card on the home page after a long absence: what is ready, what failed, what waits for you.</dd>
</dl>` },

  { id: 'models', group: 'Tools', title: 'Settings: models', html: `
<p>The «Settings» page in the header (the gear); its «General» section holds the engine, folders and language: see «Settings: general». Sections on the left: «General», «Where the models run», «H3 video», «Ref2VA», «LTX 2.5», «LTX 2.3», «WAN 2.2 5B», «Krea 2», «FLUX.2 Klein», «FLUX.3 Klein», «Writer», «LoRA»; a dot shows whether everything is in place, next to it how much disk space it takes. At the top, all models on disk in one bar. Everything is saved at once, no restart needed.</p>
<dl>
<dt data-term="Карточка модели">Model card</dt><dd>For a video model: what it can do (sound, lines, faces from a photo, to a track), «5 s scene», how long a draft takes on this machine (measured; until something is shot, an estimate), steps, license. Next to it, «in memory» or «unloaded».</dd>
<dt data-term="Выгрузить">Unload</dt><dd>A button next to the name while the model is in memory: frees VRAM; the next shoot loads the model again. The same as «Unload model» in the status bar.</dd>
<dt data-term="Веса по ролям">Weights by role</dt><dd>The main model, text encoder, video and audio VAE, LTX’s latent upscaler, Ref2VA. Each file shows where it is or where it will be downloaded, and from where, as a Hugging Face link. «Use» switches the model, «Remove» sends the file to the Windows Recycle Bin.</dd>
<dt data-term="Скачать">Download</dt><dd>Files download in the background one at a time. «Stop» keeps what’s downloaded, «Resume» continues from the same place; at the end the size is checked against Hugging Face. A file put into the folder by hand shows up on the page by itself.</dd>
<dt data-term="Сценарист">Writer</dt><dd>The writer's model is chosen here (there is no picker in the header; its name is shown in the footer), and so are the GGUF folders and download by Hugging Face link. The context and the text language are on the «Settings» page.</dd>
<dt data-term="Krea 2 — картинки">Krea 2 — pictures</dt><dd>Draws the «Picture» node in the graph, on the same worker as video (the official ComfyUI build: Krea 2 Turbo int8, Qwen3-VL 4B fp8 encoder, Qwen-Image VAE; all from Comfy-Org/Krea-2, in the worker’s weight folders). Before a picture the video model is unloaded; Krea stays in memory, and the next pictures take about 3.5 s. Krea has its own LoRA folders: each file is checked by its header — LoRA and LoKr fit, LoHa and DoRA are marked «may not apply», full weights are blocked; trigger words and previews (<code>name.png</code>, <code>name.civitai.info</code>) are shown alongside. LoRA are chosen in the «Picture» node, strength from −30 to 30; if some of a LoRA’s keys didn’t fit the model, you see it after the picture.</dd>
<dt data-term="FastWan">FastWan</dt><dd>The «WAN 2.2 5B · FastWan» model needs a separate FastWan LoRA. It is not installed with WAN: download it yourself in the «WAN 2.2 5B» section.</dd>
<dt data-term="MOSS Image">MOSS Image</dt><dd>A replacement for Krea 2 for pictures from words, off by default.<ul>
<li>Turned on in «Settings» → «General» → «Pictures from words» or on its card: «Parameters» → «Draw from words».</li>
<li>Needs a ComfyUI core 0.47 or newer; does not work in the cloud.</li>
<li>The official model needs 50 steps and CFG 3, DMD variants 10–20 steps and CFG 1.</li>
<li>It can be turned on in one «Picture» node of the graph only: the «Who draws» field.</li>
<li>The weights are chosen on its card: the official file or your own variant from the weights folder.</li>
<li>It has its own LoRA, the folder is on the «LoRA» tab; Krea 2 ones do not fit.</li>
<li>The face fix still draws with Krea 2.</li>
</ul></dd>
<dt data-term="FLUX.3 Klein">FLUX.3 Klein</dt><dd>A replacement for FLUX.2 Klein for pictures by reference, off by default (the <a href="#/help/flux3">«FLUX.2 and FLUX.3 Klein»</a> section).</dd>
<dt data-term="Папки LoRA">LoRA folders</dt><dd>Each model has its own: «LoRA» holds H3’s folders; the LTX 2.5, LTX 2.3 and WAN 2.2 5B sections have their own (one model’s LoRA don’t fit another), Krea, MOSS Image and FLUX.2 Klein have their own. A .safetensors put into a folder shows up in the list by itself.</dd>
<dt data-term="Токен Hugging Face">Hugging Face token</dt><dd>In the «H3 video» section: needed only for gated models, kept in <code>data\\hf_token</code>. «Save», «Remove».</dd>
<dt data-term="Инструменты">Tools</dt><dd>The paths to the ComfyUI core, its Python, llama-server, ffmpeg, RIFE and RTX Video moved to the «Settings» page.</dd>
<dt data-term="Скорость H3">H3 speed</dt><dd>«H3 video» → «Parameters» has the «Batch prompt encoding» switch (on): the prompts of all H3 scenes of a run are encoded in one text-encoder load — ~10–15 s faster per scene, same video, ~3 GB more RAM. «Fast attention» is now under «Settings».</dd>
<dt data-term="Папки и пути">Folders and paths</dt><dd>«Choose…» opens a Windows dialog; «As in .env» restores the value from the settings file.</dd>
</dl>` },

  { id: 'flux3', group: 'Tools', title: 'Pictures by reference: FLUX.2 and FLUX.3 Klein', html: `
<p>Scene frames, hero tries, angles and the «Picture» node by reference are drawn by FLUX.2 Klein. FLUX.3 Klein can be turned on instead.</p>
<dl>
<dt data-term="Рисовать по образцам на FLUX.3">Draw by reference with FLUX.3</dt><dd><p>«Settings» → «FLUX.3 Klein» → «Parameters». Off by default.</p><ul>
<li>the face comes out closer to the photo;</li>
<li>drawing takes about 1.7 times longer;</li>
<li>it keeps the reference's pose and clothes more often;</li>
<li>LoRAs made for FLUX.2 do not work on it: pictures are drawn without them, and the studio says so;</li>
<li>the model is new and less tried.</li></ul></dd>
<dt data-term="Веса FLUX.3">FLUX.3 weights</dt><dd><ul>
<li>the <code>black-forest-labs/flux-3-image-klein-comfy</code> repository on Hugging Face, gated access;</li>
<li>accept the licence on its page yourself and enter a Hugging Face token before downloading;</li>
<li>it shares the encoder with Krea 2 and the VAE with FLUX.2.</li></ul></dd>
<dt data-term="Шагов">Steps</dt><dd>16 for the distilled model.</dd>
</dl>` },

  { id: 'settings', group: 'Tools', title: 'Settings: general', html: `
<p>The «Settings» page in the header (the gear). What is shared by the whole app; one model's parameters are on its model card. Everything is saved at once.</p>
<dl>
<dt data-term="Картинки по тексту">Pictures from words</dt><dd>Who draws the portraits, the places and the hero's tries when there is no photo. The same choice is on the picture models' cards, «Parameters» → «Draw from words».<ul>
<li>Krea 2 is the default: living faces and light.</li>
<li>FLUX.2 Klein is about 2.5 times faster and follows the description closer, with plainer light.</li>
<li>FLUX.3 Klein is as fast, with vivid emotions and harsher skin; no LoRA.</li>
<li>MOSS Image has much detail and is the slowest; it needs a ComfyUI core 0.47 or newer.</li>
<li>Every model has its own LoRA: the «LoRA» lists show the ones that fit.</li>
<li>A «Picture» node can choose another model in its «Who draws» field.</li></ul></dd>
<dt data-term="Веса видеомоделей">Video model weights</dt><dd>Which file each model shoots with: MiniMax H3, LTX 2.5, LTX 2.3, WAN 2.2 5B. The same choice is on the model's card.
<ul>
<li>The list has the official file and your own variants from the weights folders. The studio knows them by what is inside, so the name may be any. The exception is Ref2VA for H3: inside it is the same as the plain H3, so keep «ref2va» in the name.</li>
<li>The choice takes effect from the next run. A shoot already running ends with the weights, steps and CFG it began with.</li>
<li>A scene already shot is shot anew with the chosen weights when you run it again.</li>
<li>The steps and shooting settings stay the same, so a variant has to suit them: distilled for LTX 2.5, the plain 5B for WAN.</li>
<li>H3 with TURBO in its name shoots without the Turbo LoRA, LTX 2.3 with distilled in its name without the Distilled LoRA: their speed-up is already inside. The line under the choice says how this file shoots.</li>
<li>LTX 2.3 needs a full file with the VAE, in the checkpoints folder. GGUF does not suit any model.</li>
<li>H3 scenes with a face from a photo are shot by Ref2VA, chosen separately on the H3 card.</li>
</ul></dd>
<dt data-term="Быстрое внимание">Fast attention</dt><dd>Turns on Comfy Kitchen int8 attention in the local engine. What to know:
<ul>
<li>It acts on every local model: H3, LTX, WAN, Krea, FLUX.2.</li>
<li>Speed (measured 2026-11-08): H3 ~23 % faster (74→57 s per scene), WAN 5B ~12 %; LTX 2.5, LTX 2.3, Krea 2 and FLUX.2 — no difference.</li>
<li>With the same seed the details differ from the normal mode.</li>
<li>The engine restarts at the next shoot.</li>
<li>Not applied in the cloud or on your own server.</li>
</ul></dd>
<dt data-term="Свои параметры ComfyUI">Own ComfyUI arguments</dt><dd>Extra arguments for starting the engine. Set by the COMFY_ARGS variable in .env, only shown on the page.</dd>
<dt data-term="Инструменты">Tools</dt><dd>Paths to the ComfyUI core, its Python, llama-server, ffmpeg, ffprobe, RIFE, RTX Video and the Ref2VA folder; each shows whether it was found. «Choose…» opens a Windows dialog, «As in .env» restores the value from .env or the default. A new core or Python is picked up from the next shoot.</dd>
<dt data-term="Папки">Folders</dt><dd>The folders with the H3 weights, each model's LoRA and the writer's models. The same lists are on the model cards: they are the same settings.</dd>
<dt data-term="Модель по умолчанию">Default model</dt><dd>The writer's model for all jobs. The list is the GGUF files from the writer's folders; download a new one under «Settings» → «Writer».</dd>
<dt data-term="Контекст">Context</dt><dd>How many tokens the writer keeps in memory. More means longer ideas and more memory.</dd>
<dt data-term="Язык текстов">Text language</dt><dd>The language you write ideas and read scenes in. The writer writes the texts in it, the translator translates from it.</dd>
<dt data-term="Язык интерфейса">Interface language</dt><dd>Russian or English for buttons and hints. The same as RU | EN next to «Help»; kept in this browser.</dd>
</dl>` },

  { id: 'cloud', group: 'Tools', title: 'Where the models run: the cloud', html: `
<p>«Settings» → «Where the models run». Projects, the montage and finished videos <b>always stay on this computer</b> — only where the models shoot and the writer writes changes. You can switch at any time, without restarting the studio.</p>
<div class="hc-modes">
<div class="hc-mode"><b>This computer</b><span>Your own NVIDIA card from 16 GB. Free; the weights download here.</span></div>
<div class="hc-mode on"><b>Cloud</b><span>The studio rents a GPU server itself and pays from your account at the provider. No card of your own needed.</span></div>
<div class="hc-mode"><b>Own server</b><span>The address and token of a server you started yourself — at any provider.</span></div>
</div>
<h3 class="hc-h">Getting started in the cloud</h3>
<ol class="hc-steps">
<li><b>Provider and key.</b> Pick RunPod (Vast.ai is coming soon), top up your account there, paste the API key — the studio shows the balance.</li>
<li><b>Graphics card.</b> Prices and availability are the provider’s at this minute. Pick any; the recommended one is the default.</li>
<li><b>Models.</b> Tick the sets: they download to the server’s disk (the writer always).</li>
<li><b>Deploy.</b> Disk → server → start → models → engine: ~10 minutes, you can leave the page.</li>
<li><b>Shoot as usual.</b> A stopped server starts by itself for a shoot; with no jobs it turns off.</li>
</ol>
<h3 class="hc-h">Providers</h3>
<p>RunPod is available now. Vast.ai (“soon”) comes after a test against the live service.</p>
<h3 class="hc-h">What it costs</h3>
<ul class="hc-facts">
<li><b>An hour of the server</b> — the card’s price while the server is on. The current run’s sum is in the header.</li>
<li><b>The disk with the models</b> — monthly until you delete it (≈ $5–14 for 70 GB).</li>
<li><b>Example:</b> a 1080p scene on an RTX PRO 6000 — ~1 min 15 s, ≈ $0.03–0.06; a one-minute clip of 24 scenes — ≈ $0.7–1.3.</li>
</ul>
<h3 class="hc-h">More</h3>
<dl>
<dt data-term="Ключ провайдера">Provider key</dt><dd>«Where to get a key» opens the account settings. The key is kept on this computer only, encrypted by Windows, and goes only to the provider — never to the server (RunPod gives the server a key of its own, for that server only).</dd>
<dt data-term="Видеокарта">Graphics card</dt><dd>Cards from 24 GB with fp8 and a server with 64 GB of RAM are shown — the H3 weights are made for them. <b>Recommended: RTX PRO 6000 (96 GB)</b>: H3 and its text encoder fit together, scenes go without reloading the models. 24–32 GB cards cost less per hour but are slower. If the card is taken meanwhile, the studio waits for a free one up to 15 minutes (it can be cancelled).</dd>
<dt data-term="Другой дата-центр">Another data center</dt><dd>The disk with the models lives in one data center (on Vast, on one machine). If its cards run out — «Deploy in another data center»: the server and disk are deleted, a new one is deployed where the card is free; the models download again (~10 min).</dd>
<dt data-term="Быстрый диск">Fast disk</dt><dd>After each start the server copies the weights from the network disk to its own (under a minute) — the first scene starts in seconds, not in 3 minutes.</dd>
<dt data-term="Выключать, если нет задач">Turn off when idle</dt><dd>After the chosen time without a shoot the server stops: the hour no longer runs, the models stay on the disk. 2 minutes before, the header shows «Keep on».</dd>
<dt data-term="Плашка в шапке">The header chip</dt><dd>«☁ RTX PRO 6000 · 0:27 · ≈ $1.12» — the card, the time and the sum since the last start. «Stop» stops it, «To PC» shoots on this computer (the studio asks whether to stop the server). While a server exists, the PC mode shows «Cloud is on · To cloud».</dd>
<dt data-term="Удалить всё в облаке">Delete everything in the cloud</dt><dd>The server and its disk are deleted at the provider — nothing more to pay. To shoot in the cloud again, deploy again.</dd>
<dt data-term="Свой сервер">Own server</dt><dd>The <code>ghcr.io/inikolax/remiqora-video-worker</code> image on any machine with NVIDIA: the <code>REMOTE_TOKEN</code> variable, port 8188, models in <code>/workspace/models</code>. The address must be https (http only for this computer and the local network).</dd>
</dl>` },

  { id: 'env', group: 'Tools', title: 'Settings in .env', html: `
<p>The <code>.env</code> file in the program folder (the sample is <code>.env.example</code>). All values have defaults for this machine. Paths and folders are easier to set on the «Settings» page: there they are saved to <code>data\\settings.json</code> over <code>.env</code>, without a restart.</p>
<dl>
<dt data-term="H3_MODEL_ROOTS">H3_MODEL_ROOTS</dt><dd>Folders with the weights of all worker models — H3, LTX, WAN, Krea (separated by ;): <code>diffusion_models</code>, <code>text_encoders</code>, <code>vae</code>, <code>loras</code>, <code>checkpoints</code>, <code>latent_upscale_models</code> are looked up in them. Default: <code>models</code> in the app's folder; the installer writes the folder chosen at install into <code>.env</code>. The name dates from when there was only one model.</dd>
<dt data-term="COMFY_DIR, COMFY_PYTHON">COMFY_DIR, COMFY_PYTHON</dt><dd>Where the ComfyUI core and its Python are. By default, our own: <code>engine\\ComfyUI</code> and <code>engine\\.venv</code> (installed by <code>install.bat</code>: the core at a pinned commit, torch with CUDA 13, Demucs and Whisper for song lyrics); until they exist, from Comfy Desktop. There is no ComfyUI server and no port: all models are shot by our own process using the core as a library.</dd>
<dt data-term="COMFY_INPUT, COMFY_OUTPUT">COMFY_INPUT, COMFY_OUTPUT</dt><dd>Working folders for frames and shot scenes.</dd>
<dt data-term="WORKER_LOG">WORKER_LOG</dt><dd>The video model worker’s log, default <code>data\\h3worker.log</code>.</dd>
<dt data-term="H3_UNET, H3_CLIP, H3_VAE, H3_AUDIO_VAE">H3_UNET, H3_CLIP, H3_VAE, H3_AUDIO_VAE</dt><dd>File names of the H3 model, encoder and VAE.</dd>
<dt data-term="H3_TURBO_LORA">H3_TURBO_LORA</dt><dd>The official H3 model's turbo LoRA: 8 steps without CFG. A model with the speed-up built in (TURBO in its name) shoots without it.</dd>
<dt data-term="H3_REF_UNET, H3_REF_LORA, H3_REF_DIR">H3_REF_UNET, H3_REF_LORA, H3_REF_DIR</dt><dd>The Ref2VA model, its turbo LoRA and their folder.</dd>
<dt data-term="LTX25_…, LTX23_…, WAN_…, KREA_…">LTX25_…, LTX23_…, WAN_…, KREA_…</dt><dd>Weight names of the other models: <code>LTX25_UNET</code>, <code>LTX25_CLIP</code>, <code>LTX25_VAE</code>, <code>LTX25_AUDIO_VAE</code>, <code>LTX25_UPSCALER</code>; <code>LTX23_CKPT</code>, <code>LTX23_CLIP</code>, <code>LTX23_LORA</code>, <code>LTX23_UPSCALER</code>; <code>WAN_UNET</code>, <code>WAN_CLIP</code>, <code>WAN_VAE</code>, <code>WAN_FAST_LORA</code>; <code>KREA_UNET</code>, <code>KREA_CLIP</code>, <code>KREA_VAE</code>; <code>PIC_REF_MODEL</code> (<code>flux2</code> or <code>flux3</code>), <code>FLUX3_UNET</code>, <code>FLUX3_CLIP</code>, <code>FLUX3_VAE</code>, <code>FLUX3_STEPS</code>. Looked up in the <code>H3_MODEL_ROOTS</code> folders; defaults are in <code>.env.example</code>.</dd>
<dt data-term="LORA_DIRS">LORA_DIRS</dt><dd>Folders with LoRA for H3 (separated by ;), default <code>loras\\h3</code> inside the models folder.</dd>
<dt data-term="LTX23_LORA_DIRS, LTX25_LORA_DIRS, WAN_LORA_DIRS, KREA_LORA_DIRS, MOSS_LORA_DIRS, FLUX2_LORA_DIRS">LTX23_LORA_DIRS, LTX25_LORA_DIRS, WAN_LORA_DIRS, KREA_LORA_DIRS, MOSS_LORA_DIRS, FLUX2_LORA_DIRS</dt><dd>Each model’s own LoRA folders (separated by ;). Defaults: LTX 2.3 <code>models\\loras\\ltx23</code>, LTX 2.5 <code>models\\loras\\ltx25</code>, WAN and FastWan <code>models\\loras\\wan5b</code>, Krea <code>models\\loras\\krea2</code>, MOSS Image <code>models\\loras\\moss</code>, FLUX.2 Klein <code>models\\loras\\flux2</code>.</dd>
<dt data-term="LLAMA_SERVER_BIN, LLM_DIRS, LLM_MODEL, LLM_PORT, LLM_CTX">LLAMA_SERVER_BIN, LLM_DIRS, LLM_MODEL, LLM_PORT, LLM_CTX</dt><dd>The Writer: llama-server, GGUF folders, the default model (gemma-4-E4B), the llama-server port (8191), context length (16384). llama-server is looked up in this order: the given path, <code>tools\\llama</code>, the engine of an installed LM Studio. If Windows blocks it («Smart App Control»), you need a signed build; the easiest is to install LM Studio.</dd>
<dt data-term="FFMPEG, FFPROBE, RTX_VSR, RIFE_BIN, RIFE_MODEL">FFMPEG, FFPROBE, RTX_VSR, RIFE_BIN, RIFE_MODEL</dt><dd>Joining and sound, RTX Video (1080p, 4K, HDR10), RIFE (48 fps) and its model, a folder next to the exe, default <code>rife-v4.6</code>.</dd>
<dt data-term="LYRICS_PYTHON, LYRICS_MODEL">LYRICS_PYTHON, LYRICS_MODEL</dt><dd>Song lyrics (Demucs + Whisper): the Python with them and the Whisper model (<code>large-v3</code>). Python is looked up in this order: the given one (default <code>tools\\lyrics\\.venv</code>), <code>engine\\.venv</code> if it has Demucs, the old Remiqora’s environment.</dd>
<dt data-term="HOST, PORT">HOST, PORT</dt><dd>The program’s address and port: <code>127.0.0.1</code> and 8810.</dd>
</dl>` },
]
