import { tr } from '../translate';
export async function readPhotos(input, currentCount) {
  const files = Array.from(input.files);
  input.value = '';
  if (files.length + currentCount > 5) throw new Error(tr("Maximum five photos allowed"));
  return Promise.all(files.map(async file => {
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
      throw new Error(tr("Choose a JPEG, PNG or WebP photo up to 5 MB."));
    }
    const url = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error(tr("Could not read photo")));
      reader.onload = () => resolve(reader.result);
      reader.readAsDataURL(file);
    });
    const image = new Image();
    image.src = url;
    try { await image.decode(); }
    catch { throw new Error(tr("Invalid photo. Choose a different file.")); }
    return url;
  }));
}
