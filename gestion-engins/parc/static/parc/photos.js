// Réduit les photos prises au téléphone (souvent 4 à 10 Mo) avant l'envoi :
// envoi plus rapide sur le Wi-Fi et moins de place sur le serveur.
(function () {
  var MAX = 1600, QUALITE = 0.82;
  document.querySelectorAll('input[type=file][data-reduire]').forEach(function (champ) {
    champ.addEventListener('change', function () {
      var f = champ.files && champ.files[0];
      if (!f || !/^image\/(jpeg|png|webp)/.test(f.type) || typeof DataTransfer === 'undefined') return;
      var img = new Image(), url = URL.createObjectURL(f);
      img.onload = function () {
        var r = Math.min(1, MAX / Math.max(img.width, img.height));
        if (r === 1 && f.size < 1500000) { URL.revokeObjectURL(url); return; }
        var c = document.createElement('canvas');
        c.width = Math.round(img.width * r); c.height = Math.round(img.height * r);
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        c.toBlob(function (blob) {
          URL.revokeObjectURL(url);
          if (!blob || blob.size >= f.size) return;
          try {
            var dt = new DataTransfer();
            dt.items.add(new File([blob], f.name.replace(/\.\w+$/, '') + '.jpg', { type: 'image/jpeg' }));
            champ.files = dt.files;
          } catch (e) { /* navigateur ancien : on envoie l'original */ }
        }, 'image/jpeg', QUALITE);
      };
      img.src = url;
    });
  });
  document.querySelectorAll('form').forEach(function (form) {
    form.addEventListener('submit', function () {
      var msg = form.querySelector('[data-envoi]'); if (msg) msg.hidden = false;
      var b = form.querySelector('button[type=submit]'); if (b) { b.disabled = true; b.textContent = 'Envoi…'; }
    });
  });
})();
