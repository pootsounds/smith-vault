/* The logo reads "<last name> Vault & Co. Ledger". The name is saved on the server (Data and security);
   this script also keeps a copy on the device so the logo is right from the first paint. */
(function () {
  function apply(name) {
    name = String(name || '').trim() || 'Smith';
    try { localStorage.setItem('vault-name', name); } catch (e) {}
    document.querySelectorAll('.bn').forEach(function (e) { e.textContent = name + ' Vault'; });
    document.querySelectorAll('.brand').forEach(function (b) {
      b.classList.toggle('long', name.length > 9);
      if (b.hasAttribute('aria-label')) b.setAttribute('aria-label', name + ' Vault & Co. Ledger. Est. Record of Fine Holdings');
    });
    document.title = document.title.replace(/(^|· )[^·]*Vault & Co\. Ledger/, function (m, p) { return p + name + ' Vault & Co. Ledger'; });
    var m = document.querySelector('meta[name="apple-mobile-web-app-title"]');
    if (m) m.setAttribute('content', name + ' Vault');
  }
  window.applyBrand = apply;
  var cached = ''; try { cached = localStorage.getItem('vault-name') || ''; } catch (e) {}
  if (cached) apply(cached);

  /* Opened from the iPhone or iPad Home Screen: no pinch, double-tap or tap-in-a-box zoom, like a normal app.
     navigator.standalone exists only on iOS; in a browser tab zoom keeps working. */
  if (navigator.standalone === true) {
    var v = document.querySelector('meta[name="viewport"]');
    if (v) v.setAttribute('content', v.getAttribute('content') + ', maximum-scale=1, user-scalable=no');
    document.documentElement.classList.add('nozoom');
    ['gesturestart', 'gesturechange'].forEach(function (n) {
      document.addEventListener(n, function (e) { e.preventDefault(); }, { passive: false });
    });
  }
})();
