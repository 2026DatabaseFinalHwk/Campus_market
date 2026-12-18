// 只由模拟接口调用。图片二进制存在 IndexedDB，商品记录中仅保存短编号。
const storeName = "images";
const isKey = (value) => typeof value === "string" && /^cm-photo:[a-f0-9]{32}$/.test(value);
const day = 24 * 60 * 60 * 1000;

function newKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return "cm-photo:" + [...bytes].map((n) => n.toString(16).padStart(2, "0")).join("");
}

function transaction(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("cm-market-preview-photos", 1);
    open.onupgradeneeded = () => {
      const store = open.result.createObjectStore(storeName);
      store.createIndex("created", "created");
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

// 本次新图片全部写完再更新商品，商品保存失败时回收新图，保留原图可供重试。
export async function savePhotos(product, previous, products, save) {
  const added = new Map();
  product.image_urls = product.image_urls.map((entry) => {
    if (!(entry instanceof Blob)) return entry;
    const key = newKey();
    added.set(key, entry);
    return key;
  });
  const linked = new Set(products.flatMap((p) => p.image_urls).filter(isKey));
  if (added.size) {
    try {
      await transaction("readwrite", (store) => {
        const created = Date.now();
        for (const [id, blob] of added) store.add({ created, blob }, id);
        // 再次保存时清理超过一天且已不在当前模拟商品中的旧图。
        const cursor = store.index("created").openKeyCursor(IDBKeyRange.upperBound(created - day));
        cursor.onsuccess = () => {
          const row = cursor.result;
          if (!row) return;
          if (!linked.has(row.primaryKey)) store.delete(row.primaryKey);
          row.continue();
        };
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
  await removePhotos(previous.filter((key) => isKey(key) && !linked.has(key)));
  return product;
}
