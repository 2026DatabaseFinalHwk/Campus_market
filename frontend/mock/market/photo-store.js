// 只由模拟接口调用。图片二进制存在 IndexedDB，商品记录中仅保存短编号。
const storeName = "images";
const isKey = (value) => typeof value === "string" && /^cm-photo:[a-f0-9]{32}$/.test(value);

// 复制标签页会复制商品记录，但两个页面仍引用同一份图片。按照片编号共享读锁。
const readers = new Map();
export function retainPhotos(products) {
  if (!navigator.locks) return;
  for (const product of products) {
    for (const key of product.image_urls || []) {
      if (!isKey(key) || readers.has(key)) continue;
      let release;
      const lifetime = new Promise((resolve) => {
        release = resolve;
      });
      const held = navigator.locks.request(key, { mode: "shared" }, () => lifetime);
      readers.set(key, { release, held });
      held.catch(() => readers.delete(key));
    }
  }
}
window.addEventListener("pagehide", () => {
  for (const reader of readers.values()) reader.release();
  readers.clear();
});

function newKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return "cm-photo:" + [...bytes].map((n) => n.toString(16).padStart(2, "0")).join("");
}

function transaction(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("cm-market-preview-photos", 1);
    open.onupgradeneeded = () => {
      open.result.createObjectStore(storeName);
    };
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      let tx;
      try {
        tx = db.transaction(storeName, mode);
        tx.oncomplete = () => resolve();
        tx.onabort = () => reject(tx.error);
        action(tx.objectStore(storeName));
      } catch (error) {
        tx?.abort();
        reject(error);
      } finally {
        db.close();
      }
    };
  });
}

export async function loadPhotos(keys, previews) {
  const pending = new Set(keys.filter((key) => isKey(key) && !previews.has(key)));
  if (!pending.size) return;
  // 列表只读每件商品的封面。浏览器清理过本地记录时沿用默认图。
  await transaction("readonly", (store) => {
    for (const key of pending) {
      const read = store.get(key);
      read.onsuccess = () => {
        const blob = read.result?.blob;
        if (blob instanceof Blob && ["image/jpeg", "image/png"].includes(blob.type) && !previews.has(key))
          previews.set(key, URL.createObjectURL(blob));
      };
    }
  }).catch(() => {});
}

async function removePhotos(keys) {
  if (!keys.length) return;
  await transaction("readwrite", (store) => {
    for (const key of keys) store.delete(key);
  }).catch(() => {});
}

async function retirePhoto(key) {
  const reader = readers.get(key);
  // 无法确认其他页面是否仍在使用时，保留浏览器中的副本。
  if (!reader) return;
  readers.delete(key);
  reader.release();
  await reader.held;
  await navigator.locks.request(key, { ifAvailable: true }, (lock) => {
    if (lock) return removePhotos([key]);
  });
}

// 本次新图片全部写完再更新商品，商品保存失败时回收新图，保留原图可供重试。
export async function savePhotos(product, previous, products, save) {
  const added = new Map();
  product.image_urls = product.image_urls.map((entry) => {
    if (!(entry instanceof Blob)) return entry;
    const key = newKey();
    added.set(key, entry);
    return key;
  });
  if (added.size) {
    try {
      await transaction("readwrite", (store) => {
        for (const [id, blob] of added) store.add({ blob }, id);
      });
    } catch {
      throw Error("浏览器未能保存图片，请检查本地存储权限或可用空间，再重试。");
    }
  }
  try {
    save(product);
  } catch (error) {
    await removePhotos([...added.keys()]);
    throw error;
  }
  // IndexedDB 跨标签页共享，当前页的商品列表无法判断其他标签页的照片是否过期。
  // 仅回收本次编辑明确移除、且当前列表没有再使用的照片。
  const removed = previous.filter(
    (key) => isKey(key) && !products.some((item) => item.image_urls?.includes(key)),
  );
  await Promise.allSettled(removed.map(retirePhoto));
  return product;
}
