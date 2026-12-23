// The page a space shows when it has nothing of its own: the text is the hash.
document.getElementById('t').textContent = decodeURIComponent(location.hash.slice(1));
