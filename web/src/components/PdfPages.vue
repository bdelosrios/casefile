<script setup>
// Shows a PDF page by page and, when placing, reports where the person clicked
// in PDF points from the bottom-left corner, which is how marks are stored.
import { onMounted, ref, watch, nextTick } from 'vue'
import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

const props = defineProps({
  data: { type: Uint8Array, default: null },
  marks: { type: Array, default: () => [] },
  placing: { type: Boolean, default: false },
})
const emit = defineEmits(['place', 'loaded'])
const SCALE = 1.25
const pages = ref([])
const canvases = ref([])

async function render() {
  pages.value = []
  if (!props.data) return
  const document = await pdfjs.getDocument({ data: props.data.slice() }).promise
  const loaded = []
  for (let number = 1; number <= document.numPages; number += 1) {
    const page = await document.getPage(number)
    const viewport = page.getViewport({ scale: SCALE })
    loaded.push({ number, page, viewport, width: viewport.width, height: viewport.height })
  }
  pages.value = loaded
  await nextTick()
  for (const [index, item] of loaded.entries()) {
    const canvas = canvases.value[index]
    canvas.width = item.width
    canvas.height = item.height
    await item.page.render({ canvasContext: canvas.getContext('2d'), viewport: item.viewport, canvas }).promise
  }
  emit('loaded', loaded.length)
}

function click(event, item) {
  if (!props.placing) return
  const box = event.currentTarget.getBoundingClientRect()
  emit('place', {
    page: item.number,
    x: (event.clientX - box.left) / SCALE,
    y: (item.height - (event.clientY - box.top)) / SCALE,
  })
}

function style(mark, item) {
  return {
    left: `${mark.x * SCALE}px`,
    top: `${item.height - (mark.y + mark.height) * SCALE}px`,
    width: `${mark.width * SCALE}px`,
    height: `${mark.height * SCALE}px`,
  }
}

onMounted(render)
watch(() => props.data, render)
</script>

<template>
  <div class="pdf-pages">
    <div v-for="(item, index) in pages" :key="item.number" class="pdf-page" :class="{ placing }" :style="{ width: `${item.width}px`, height: `${item.height}px` }" :data-test="`pdf-page-${item.number}`" @click="click($event, item)">
      <canvas :ref="(element) => { canvases[index] = element }" />
      <div v-for="mark in marks.filter((m) => m.page === item.number)" :key="mark.label" class="pdf-mark" :class="{ done: mark.done, mine: mark.mine }" :style="style(mark, item)">{{ mark.label }}</div>
    </div>
  </div>
</template>

<style scoped>
.pdf-pages { overflow: auto; max-height: 78vh; background: rgb(var(--v-theme-surface-container-high)); padding: 16px; border-radius: 16px; }
.pdf-page { position: relative; margin: 0 auto 16px; background: #fff; border-radius: 2px; box-shadow: 0 1px 3px rgba(31, 31, 31, 0.2), 0 4px 12px rgba(31, 31, 31, 0.08); }
.pdf-page:last-child { margin-bottom: 0; }
.pdf-page.placing { cursor: crosshair; }
.pdf-mark { position: absolute; border: 2px dashed rgb(var(--v-theme-primary)); border-radius: 6px; background: rgba(var(--v-theme-primary), 0.1); font-size: 12px; font-weight: 500; padding: 2px 6px; overflow: hidden; color: rgb(var(--v-theme-on-primary-container)); }
.pdf-mark.mine { border-style: solid; background: rgba(var(--v-theme-secondary), 0.14); border-color: rgb(var(--v-theme-secondary)); color: rgb(var(--v-theme-on-secondary-container)); }
.pdf-mark.done { border: 0; background: transparent; color: transparent; }
</style>
