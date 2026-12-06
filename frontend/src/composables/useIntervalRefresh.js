export function createIntervalRefreshController({
  refresh,
  setIntervalFn = window.setInterval,
  clearIntervalFn = window.clearInterval
}) {
  let timer = null

  function start(delayMs) {
    if (timer) {
      return
    }
    timer = setIntervalFn(() => {
      Promise.resolve(refresh()).catch(() => null)
    }, delayMs)
  }

  function stop() {
    if (!timer) {
      return
    }
    clearIntervalFn(timer)
    timer = null
  }

  return {
    start,
    stop,
    isRunning: () => Boolean(timer)
  }
}
