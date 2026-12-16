package com.sharmakirana.smartstock.ui

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.view.ViewGroup
import android.webkit.ConsoleMessage
import android.webkit.JavascriptInterface
import android.webkit.JsResult
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color as ComposeColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import java.security.KeyStore
import java.util.concurrent.atomic.AtomicBoolean
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

private class AndroidSecureTokenBridge(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(
        "smartstock_secure_auth_prefs",
        Context.MODE_PRIVATE
    )
    private val keyAlias = "in.sharmakirana.smartstock.authkey.v1"
    private val gcmIvLen = 12
    private val gcmTagBits = 128

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(keyAlias, null) as? SecretKey)?.let { return it }

        val keyGen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        val spec = KeyGenParameterSpec.Builder(
            keyAlias,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        keyGen.init(spec)
        return keyGen.generateKey()
    }

    private fun encryptValue(plain: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        val combined = ByteArray(iv.size + ciphertext.size)
        System.arraycopy(iv, 0, combined, 0, iv.size)
        System.arraycopy(ciphertext, 0, combined, iv.size, ciphertext.size)
        return "v1:" + Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun decryptValue(encoded: String): String? {
        if (!encoded.startsWith("v1:")) return null
        val raw = Base64.decode(encoded.removePrefix("v1:"), Base64.NO_WRAP)
        if (raw.size <= gcmIvLen) return null
        val iv = raw.copyOfRange(0, gcmIvLen)
        val ciphertext = raw.copyOfRange(gcmIvLen, raw.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(gcmTagBits, iv))
        val plain = cipher.doFinal(ciphertext)
        return String(plain, Charsets.UTF_8)
    }

    @JavascriptInterface
    fun getItem(key: String): String? {
        val stored = prefs.getString(key, null) ?: return null
        return try {
            decryptValue(stored)
        } catch (_: Exception) {
            prefs.edit().remove(key).apply()
            null
        }
    }

    @JavascriptInterface
    fun setItem(key: String, value: String) {
        try {
            val encrypted = encryptValue(value)
            prefs.edit().putString(key, encrypted).apply()
        } catch (_: Exception) {}
    }

    @JavascriptInterface
    fun removeItem(key: String) {
        prefs.edit().remove(key).apply()
    }

    @JavascriptInterface
    fun clearAll() {
        prefs.edit().clear().apply()
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun SmartStockWebView(
    initialUrl: String = "file:///android_asset/stitch/screens/01_signin.html",
    modifier: Modifier = Modifier
) {
    var webViewInstance by remember { mutableStateOf<WebView?>(null) }
    var canGoBack by remember { mutableStateOf(false) }
    val isDestroyed = remember { AtomicBoolean(false) }
    val appContext = LocalContext.current.applicationContext

    BackHandler(enabled = canGoBack) {
        webViewInstance?.let { wv ->
            if (!isDestroyed.get() && wv.canGoBack()) {
                wv.goBack()
            }
        }
    }

    val connectivityManager = remember {
        appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    }

    DisposableEffect(webViewInstance) {
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                val wv = webViewInstance ?: return
                wv.post {
                    if (!isDestroyed.get() && wv.isAttachedToWindow) {
                        wv.evaluateJavascript(
                            "window.dispatchEvent(new CustomEvent('smartstock:network-change',{detail:{online:true}}));",
                            null
                        )
                    }
                }
            }

            override fun onLost(network: Network) {
                val wv = webViewInstance ?: return
                wv.post {
                    if (isDestroyed.get() || !wv.isAttachedToWindow) return@post
                    val caps = connectivityManager.getNetworkCapabilities(connectivityManager.activeNetwork)
                    val stillOnline = caps?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
                    if (!stillOnline) {
                        wv.evaluateJavascript(
                            "window.dispatchEvent(new CustomEvent('smartstock:network-change',{detail:{online:false}}));",
                            null
                        )
                    }
                }
            }
        }
        try {
            connectivityManager.registerDefaultNetworkCallback(callback)
        } catch (_: Exception) {}

        onDispose {
            try {
                connectivityManager.unregisterNetworkCallback(callback)
            } catch (_: Exception) {}
        }
    }

    Box(
        modifier = modifier
            .fillMaxSize()
            .background(ComposeColor(0xFFF6FAF5))
    ) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { context ->
                WebView(context).apply {
                    layoutParams = ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.MATCH_PARENT
                    )

                    setBackgroundColor(Color.parseColor("#F6FAF5"))
                    isVerticalScrollBarEnabled = false
                    isHorizontalScrollBarEnabled = false

                    settings.apply {
                        javaScriptEnabled = true
                        domStorageEnabled = true
                        databaseEnabled = true
                        allowFileAccess = true
                        allowContentAccess = true
                        allowFileAccessFromFileURLs = true
                        allowUniversalAccessFromFileURLs = true
                        useWideViewPort = true
                        loadWithOverviewMode = true
                        cacheMode = WebSettings.LOAD_DEFAULT
                        mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                        textZoom = 100
                    }

                    addJavascriptInterface(AndroidSecureTokenBridge(context), "SmartStockNativeKeychain")

                    webChromeClient = object : WebChromeClient() {
                        private fun resolveSafe(handled: AtomicBoolean, action: () -> Unit) {
                            if (handled.compareAndSet(false, true)) {
                                action()
                            }
                        }

                        override fun onJsAlert(
                            view: WebView?,
                            url: String?,
                            message: String?,
                            result: JsResult?
                        ): Boolean {
                            val act = context as? Activity
                            if (act != null && (act.isFinishing || act.isDestroyed)) {
                                result?.confirm()
                                return true
                            }
                            val handled = AtomicBoolean(false)
                            AlertDialog.Builder(context)
                                .setTitle("SmartStock")
                                .setMessage(message ?: "")
                                .setPositiveButton("OK") { _, _ -> resolveSafe(handled) { result?.confirm() } }
                                .setOnCancelListener { resolveSafe(handled) { result?.cancel() } }
                                .setOnDismissListener { resolveSafe(handled) { result?.cancel() } }
                                .show()
                            return true
                        }

                        override fun onJsConfirm(
                            view: WebView?,
                            url: String?,
                            message: String?,
                            result: JsResult?
                        ): Boolean {
                            val act = context as? Activity
                            if (act != null && (act.isFinishing || act.isDestroyed)) {
                                result?.cancel()
                                return true
                            }
                            val handled = AtomicBoolean(false)
                            AlertDialog.Builder(context)
                                .setTitle("SmartStock")
                                .setMessage(message ?: "")
                                .setPositiveButton("OK") { _, _ -> resolveSafe(handled) { result?.confirm() } }
                                .setNegativeButton("Cancel") { _, _ -> resolveSafe(handled) { result?.cancel() } }
                                .setOnCancelListener { resolveSafe(handled) { result?.cancel() } }
                                .setOnDismissListener { resolveSafe(handled) { result?.cancel() } }
                                .show()
                            return true
                        }

                        override fun onConsoleMessage(consoleMessage: ConsoleMessage?): Boolean {
                            return super.onConsoleMessage(consoleMessage)
                        }
                    }

                    webViewClient = object : WebViewClient() {
                        override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                            super.onPageStarted(view, url, favicon)
                            if (url == null || !url.startsWith("file:///android_asset/")) return
                            val configJs = """
                                window.__SMARTSTOCK_CONFIG__ = window.__SMARTSTOCK_CONFIG__ || {};
                                window.__SMARTSTOCK_CONFIG__.IS_MOBILE_STANDALONE = true;
                                window.__SMARTSTOCK_CONFIG__.PLATFORM = 'android';
                                window.__SMARTSTOCK_CONFIG__.SUPABASE_URL = 'https://txpvoqdecsjpmklelxdb.supabase.co';
                                window.__SMARTSTOCK_CONFIG__.SUPABASE_ANON_KEY = 'sb_publishable_DqASD4D7F49BYOwTNS9Q0w_ZgVLe4fZ';
                                window.__SMARTSTOCK_CONFIG__.API_BASE_URL = '';
                                window.__SMARTSTOCK_CONFIG__.APP_VERSION = '2.11.0';
                                window.__SMARTSTOCK_CONFIG__.APP_BUILD = '11';
                            """.trimIndent()
                            view?.evaluateJavascript(configJs, null)
                        }

                        override fun shouldOverrideUrlLoading(
                            view: WebView?,
                            request: WebResourceRequest?
                        ): Boolean {
                            val uri = request?.url ?: return true
                            val uriStr = uri.toString()
                            if (uriStr.startsWith("file:///android_asset/")) {
                                return false
                            }
                            val scheme = uri.scheme?.lowercase()
                            if (scheme == "http" || scheme == "https" || scheme == "tel" || scheme == "mailto" || scheme == "sms") {
                                try {
                                    context.startActivity(Intent(Intent.ACTION_VIEW, uri))
                                } catch (_: Exception) {}
                            }
                            return true
                        }

                        override fun doUpdateVisitedHistory(
                            view: WebView?,
                            url: String?,
                            isReload: Boolean
                        ) {
                            super.doUpdateVisitedHistory(view, url, isReload)
                            canGoBack = view?.canGoBack() == true
                        }
                    }

                    loadUrl(initialUrl)
                    webViewInstance = this
                }
            },
            update = { wv ->
                webViewInstance = wv
            }
        )
    }

    DisposableEffect(Unit) {
        onDispose {
            isDestroyed.set(true)
            webViewInstance?.destroy()
        }
    }
}
