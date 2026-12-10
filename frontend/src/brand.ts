const assets = import.meta.glob<string>('./assets/brand/*.webp', { eager: true, import: 'default', query: '?url' })

export type BrandIllustration = 'understand' | 'index' | 'scan' | 'notes' | 'merge' | 'split' | 'rotate' | 'extract' | 'convert'
type BrandAsset = BrandIllustration | 'import' | 'import-small'

export function brandAsset(name: BrandAsset) {
  return assets[`./assets/brand/${name}.webp`]
}
