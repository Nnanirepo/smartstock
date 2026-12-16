import Network
import SwiftUI
import WebKit

final class WebViewHolder: ObservableObject {
    weak var webView: WKWebView?
}

struct WebView: UIViewRepresentable {
    let url: URL
    @ObservedObject var holder: WebViewHolder

    func makeCoordinator() -> Coordinator {
        Coordinator(self)
    }

    static func makeBootstrapUserScript() -> WKUserScript {
        let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "2.11.0"
        let buildNumber = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "11"
        let keychainSnapshotJSON = KeychainStore.shared.exportAllAsJSON()

        return WKUserScript(
            source: """
            (function() {
              window.__SMARTSTOCK_CONFIG__ = window.__SMARTSTOCK_CONFIG__ || {};
              window.__SMARTSTOCK_CONFIG__.IS_MOBILE_STANDALONE = true;
              window.__SMARTSTOCK_CONFIG__.PLATFORM = 'ios';
              window.__SMARTSTOCK_CONFIG__.SUPABASE_URL = 'https://txpvoqdecsjpmklelxdb.supabase.co';
              window.__SMARTSTOCK_CONFIG__.SUPABASE_ANON_KEY = 'sb_publishable_DqASD4D7F49BYOwTNS9Q0w_ZgVLe4fZ';
              window.__SMARTSTOCK_CONFIG__.API_BASE_URL = '';
              window.__SMARTSTOCK_CONFIG__.APP_VERSION = '\(appVersion)';
              window.__SMARTSTOCK_CONFIG__.APP_BUILD = '\(buildNumber)';

              var _kcCache = \(keychainSnapshotJSON);
              window.SmartStockNativeKeychain = {
                getItem: function(k) {
                  return Object.prototype.hasOwnProperty.call(_kcCache, k) ? _kcCache[k] : null;
                },
                setItem: function(k, v) {
                  _kcCache[k] = String(v);
                  try {
                    window.webkit.messageHandlers.smartstockKeychain.postMessage({
                      action: 'set',
                      key: String(k),
                      value: String(v)
                    });
                  } catch (e) {}
                },
                removeItem: function(k) {
                  delete _kcCache[k];
                  try {
                    window.webkit.messageHandlers.smartstockKeychain.postMessage({
                      action: 'remove',
                      key: String(k)
                    });
                  } catch (e) {}
                },
                clearAll: function() {
                  _kcCache = {};
                  try {
                    window.webkit.messageHandlers.smartstockKeychain.postMessage({
                      action: 'clear'
                    });
                  } catch (e) {}
                }
              };
            })();
            """,
            injectionTime: .atDocumentStart,
            forMainFrameOnly: true
        )
    }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.defaultWebpagePreferences.allowsContentJavaScript = true
        config.websiteDataStore = .default()
        config.preferences.setValue(true, forKey: "allowFileAccessFromFileURLs")
        config.setValue(true, forKey: "allowUniversalAccessFromFileURLs")

        config.userContentController.addUserScript(WebView.makeBootstrapUserScript())
        config.userContentController.add(context.coordinator, name: "smartstockKeychain")

        let webView = WKWebView(frame: .zero, configuration: config)
        webView.uiDelegate = context.coordinator
        webView.navigationDelegate = context.coordinator
        webView.scrollView.bounces = true
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.isOpaque = false
        webView.backgroundColor = UIColor(red: 246/255, green: 250/255, blue: 245/255, alpha: 1.0)

        holder.webView = webView
        context.coordinator.startNetworkMonitor(for: webView)

        if url.isFileURL {
            let baseDir = url.deletingLastPathComponent().deletingLastPathComponent()
            webView.loadFileURL(url, allowingReadAccessTo: baseDir)
        } else {
            let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
            webView.load(request)
        }
        return webView
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {
        holder.webView = uiView
    }

    static func dismantleUIView(_ uiView: WKWebView, coordinator: Coordinator) {
        coordinator.stopNetworkMonitor()
        uiView.configuration.userContentController.removeScriptMessageHandler(forName: "smartstockKeychain")
    }

    class Coordinator: NSObject, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
        var parent: WebView
        private var monitor: NWPathMonitor?
        private var lastOnlineState: Bool?

        init(_ parent: WebView) {
            self.parent = parent
        }

        func startNetworkMonitor(for webView: WKWebView) {
            let pathMonitor = NWPathMonitor()
            self.monitor = pathMonitor
            pathMonitor.pathUpdateHandler = { [weak self, weak webView] path in
                let isOnline = (path.status == .satisfied)
                DispatchQueue.main.async {
                    guard let self = self, let wv = webView else { return }
                    if self.lastOnlineState != isOnline {
                        self.lastOnlineState = isOnline
                        let iface = path.usesInterfaceType(.cellular) ? "cellular" : (path.usesInterfaceType(.wifi) ? "wifi" : "other")
                        let js = "window.dispatchEvent(new CustomEvent('smartstock:network-change',{detail:{online:\(isOnline ? "true" : "false"),interface:'\(iface)'}}));"
                        wv.evaluateJavaScript(js, completionHandler: nil)
                    }
                }
            }
            pathMonitor.start(queue: DispatchQueue(label: "in.sharmakirana.smartstock.netmon"))
        }

        func stopNetworkMonitor() {
            monitor?.cancel()
            monitor = nil
        }

        func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.name == "smartstockKeychain",
                  let body = message.body as? [String: Any],
                  let action = body["action"] as? String else {
                return
            }

            switch action {
            case "set":
                if let key = body["key"] as? String, let val = body["value"] as? String {
                    KeychainStore.shared.set(key: key, value: val)
                }
            case "remove":
                if let key = body["key"] as? String {
                    KeychainStore.shared.remove(key: key)
                }
            case "clear":
                KeychainStore.shared.clearAll()
            default:
                return
            }

            userContentController.removeAllUserScripts()
            userContentController.addUserScript(WebView.makeBootstrapUserScript())
        }

        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let targetUrl = navigationAction.request.url else {
                decisionHandler(.cancel)
                return
            }
            if targetUrl.isFileURL {
                let bundleRoot = Bundle.main.bundleURL.standardizedFileURL.path
                let candidatePath = targetUrl.standardizedFileURL.path
                if candidatePath.hasPrefix(bundleRoot) {
                    decisionHandler(.allow)
                    return
                }
                decisionHandler(.cancel)
                return
            }
            if let scheme = targetUrl.scheme?.lowercased(), ["https", "http", "tel", "mailto", "sms"].contains(scheme) {
                UIApplication.shared.open(targetUrl, options: [:], completionHandler: nil)
            }
            decisionHandler(.cancel)
        }

        private func topMostPresenter() -> UIViewController? {
            guard let windowScene = UIApplication.shared.connectedScenes.first as? UIWindowScene,
                  var topVC = windowScene.windows.first(where: { $0.isKeyWindow })?.rootViewController ?? windowScene.windows.first?.rootViewController else {
                return nil
            }
            while let presented = topVC.presentedViewController {
                topVC = presented
            }
            return topVC
        }

        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            guard let topVC = topMostPresenter(), topVC.presentedViewController == nil else {
                completionHandler()
                return
            }
            let alert = UIAlertController(title: "SmartStock", message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "OK", style: .default, handler: { _ in completionHandler() }))
            topVC.present(alert, animated: true)
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            guard let topVC = topMostPresenter(), topVC.presentedViewController == nil else {
                completionHandler(false)
                return
            }
            let alert = UIAlertController(title: "SmartStock", message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "Cancel", style: .cancel, handler: { _ in completionHandler(false) }))
            alert.addAction(UIAlertAction(title: "OK", style: .default, handler: { _ in completionHandler(true) }))
            topVC.present(alert, animated: true)
        }
    }
}

struct ContentView: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var webHolder = WebViewHolder()
    @State private var webURL: URL? = nil

    var body: some View {
        ZStack {
            Color(red: 246/255, green: 250/255, blue: 245/255)
                .ignoresSafeArea()

            if let url = webURL {
                WebView(url: url, holder: webHolder)
                    .ignoresSafeArea()
            } else {
                VStack(spacing: 16) {
                    ProgressView()
                    Text("SmartStock")
                        .font(.headline)
                        .foregroundColor(Color(red: 11/255, green: 49/255, blue: 39/255))
                    Text("Initializing Cloud Session...")
                        .font(.subheadline)
                        .foregroundColor(.secondary)
                }
            }
        }
        .onAppear {
            loadBundledStartURL()
        }
        .onChange(of: scenePhase) { newPhase in
            if newPhase == .active {
                webHolder.webView?.evaluateJavaScript(
                    "window.dispatchEvent(new CustomEvent('smartstock:app-foreground'));",
                    completionHandler: nil
                )
            }
        }
    }

    private func loadBundledStartURL() {
        if let bundlePath = Bundle.main.path(forResource: "01_signin", ofType: "html", inDirectory: "stitch/screens") {
            self.webURL = URL(fileURLWithPath: bundlePath)
            return
        }
        if let localPath = Bundle.main.resourceURL?.appendingPathComponent("stitch/screens/01_signin.html"),
           FileManager.default.fileExists(atPath: localPath.path) {
            self.webURL = localPath
            return
        }
        if let bundlePath = Bundle.main.path(forResource: "02_overview", ofType: "html", inDirectory: "stitch/screens") {
            self.webURL = URL(fileURLWithPath: bundlePath)
            return
        }
    }
}
