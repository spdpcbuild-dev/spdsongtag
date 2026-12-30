// Statistics: nothing is loaded from Google before the visitor agrees.
const consent = document.querySelector('.consent');
if (consent) {
  const {stream} = consent.dataset;
  const key = 'spdsongtag-statistics';
  // Other SPD project pages share this host: only the visitor cookie and this stream's own one are removed.
  const cookies = ['_ga', '_ga_' + stream.slice(2)];
  let running = false;
  const measure = () => {
    if (running) return;
    running = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function gtag() { window.dataLayer.push(arguments); };
    window.gtag('consent', 'default', {
      ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied', analytics_storage: 'granted'
    });
    window.gtag('js', new Date());
    window.gtag('config', stream, {
      allow_google_signals: false, allow_ad_personalization_signals: false
    });
    const script = document.createElement('script');
    script.async = true;
    script.src = 'https://www.googletagmanager.com/gtag/js?id=' + stream;
    document.head.append(script);
  };
  // Withdrawing consent stops the measuring at once and removes this page's cookies.
  const stop = () => {
    window['ga-disable-' + stream] = true;
    for (const name of cookies) {
      for (const domain of ['', '; domain=' + location.hostname, '; domain=.' + location.hostname]) {
        document.cookie = name + '=; path=/; max-age=0' + domain;
      }
    }
  };
  let choice = null;
  try { choice = localStorage.getItem(key); } catch { /* without storage the question returns on the next page */ }
  if (choice === 'yes') measure();
  else if (choice !== 'no') consent.hidden = false;
  for (const button of consent.querySelectorAll('[data-consent]')) {
    button.addEventListener('click', () => {
      const answer = button.dataset.consent;
      consent.hidden = true;
      try { localStorage.setItem(key, answer); } catch { /* the answer then holds for this page only */ }
      if (answer === 'yes') {
        window['ga-disable-' + stream] = false;
        measure();
      } else stop();
    });
  }
  const again = document.querySelector('[data-consent-again]');
  again.hidden = false;
  again.addEventListener('click', () => {
    consent.hidden = false;
    consent.querySelector('button').focus();
  });
}
