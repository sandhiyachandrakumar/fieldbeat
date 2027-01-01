// Browser GPS helpers: best-of-several fix, friendly errors, distance.
export function distanceMeters(lat1, lng1, lat2, lng2) {
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(a));
}

export function gpsSupport() {
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    return "This browser cannot read your location.";
  }
  if (!window.isSecureContext) {
    return "Location needs a secure (https) connection.";
  }
  return null;
}

export function describeGeoError(err) {
  if (err && err.code === 1) {
    return "Location permission was denied. Allow it in your browser " +
      "settings, then try again.";
  }
  if (err && err.code === 2) {
    return "Your device could not find its position. Move near a window " +
      "or outdoors and try again.";
  }
  if (err && err.code === 3) {
    return "Finding your location took too long. Try again.";
  }
  return (err && err.message) || "Could not read your location.";
}

// Watch for a few seconds and keep the most accurate reading.
export function acquireLocation({ maxWaitMs = 9000, goodEnoughM = 25 } = {}) {
  return new Promise((resolve, reject) => {
    const problem = gpsSupport();
    if (problem) {
      reject(new Error(problem));
      return;
    }
    let best = null;
    let finished = false;
    let watchId = null;
    let timer = null;
    const end = (error) => {
      if (finished) {
        return;
      }
      finished = true;
      navigator.geolocation.clearWatch(watchId);
      clearTimeout(timer);
      if (best) {
        resolve(best);
      } else {
        reject(error);
      }
    };
    watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const reading = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
        };
        if (!best || reading.accuracy < best.accuracy) {
          best = reading;
        }
        if (reading.accuracy <= goodEnoughM) {
          end();
        }
      },
      (err) => end(err),
      { enableHighAccuracy: true, timeout: maxWaitMs, maximumAge: 0 }
    );
    timer = setTimeout(() => end({ code: 3 }), maxWaitMs);
  });
}
