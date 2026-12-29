import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    id("com.chaquo.python")
}
chaquopy {
    defaultConfig {
        version = "3.13"
        // "py" is the Windows launcher; GitHub's Linux machines have python3.13.
        if (System.getProperty("os.name").startsWith("Windows")) buildPython("py", "-3.13") else buildPython("python3.13")

        pip {
            // The REAL backend (copied here as-is by syncBackend below) runs on this host too - this is
            // backend/requirements.txt, trimmed to what it actually needs:
            // pydantic<2 instead of ==2.10.6 (v2 depends on pydantic-core,
            // a Rust extension with no Android wheel and no Rust toolchain
            // in Chaquopy to build one - see app/core/pydantic_compat.py for
            // how the same source tree supports both), no pydantic-settings
            // (v1's BaseSettings lives in pydantic itself), no typer/
            // openpyxl (app/cli.py and scripts/ aren't copied here at all),
            // no litert-lm-api (no local LLM on this build - app/llm/router.py
            // already degrades gracefully without it), plain uvicorn not
            // uvicorn[standard] (the extras need C extensions this app
            // never uses - see the original scoping in git history).
            install("fastapi==0.115.6")
            install("uvicorn==0.34.0")
            install("sqlalchemy==2.0.41")
            install("pydantic<2")
            install("google-api-python-client==2.158.0")
            install("google-auth==2.38.0")
            install("apscheduler==3.11.0")
            install("python-dotenv==1.0.1")
            install("python-multipart==0.0.20")
            // users_registry.yaml (app/security/user_registry.py) - pure Python. Missing
            // this crashed the app on startup ("No module named 'yaml'"), since
            // app.core.db imports the registry before anything else runs.
            install("PyYAML==6.0.3")
            // Deliberately NOT cryptography: it's only needed to encrypt the
            // desktop's uploaded Google keys (app/security/credentials_crypto.py imports
            // it lazily), and this host only reads its own plain key file.
        }
    }
}

// "1.6" on a tagged commit, "1.6+3" three commits later (same as frontend/vite.config.ts).
val gitVersion = providers.exec {
    workingDir = rootDir
    commandLine("git", "describe", "--tags", "--match", "v*")
    isIgnoreExitValue = true
}.standardOutput.asText.map { it.trim().removePrefix("v").replace(Regex("-(\\d+)-g[0-9a-f]+$"), "+$1").ifEmpty { "dev" } }

// Rises with every commit, so each build can replace the one before it (Android
// refuses a lower or equal number from anywhere but adb).
val gitCount = providers.exec {
    workingDir = rootDir
    commandLine("git", "rev-list", "--count", "HEAD")
    isIgnoreExitValue = true
}.standardOutput.asText.map { it.trim().toIntOrNull() ?: 1 }

// The app's signing key, kept outside the repo. An update is only accepted when
// it is signed with the same key, so it must never be lost or replaced: the
// folder holds the key and its password and is backed up by hand.
// BUDGET_SIGNING_DIR points elsewhere; without the folder, debug builds use
// Android's own debug key and release builds stop with a clear message.
val signingDir = file(System.getenv("BUDGET_SIGNING_DIR") ?: "${System.getProperty("user.home")}/.budget-tracker-signing")
val signingProps = signingDir.resolve("signing.properties").takeIf { it.isFile }?.let { f ->
    Properties().apply { f.inputStream().use { load(it) } }
}

android {
    namespace = "com.sd.budgetdashboard"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.sd.budgetdashboard"
        minSdk = 24
        targetSdk = 37
        // -PversionCode, -PupdateUrl and -Pabi are for trying an update on an
        // emulator (docs/phone.md); a normal build uses none of them.
        versionCode = providers.gradleProperty("versionCode").map { it.toInt() }.orElse(gitCount).get()
        buildConfigField(
            "String", "UPDATE_URL",
            "\"" + providers.gradleProperty("updateUrl").getOrElse("https://api.github.com/repos/Sagnik-Das-03/budget-tracker/releases/latest") + "\"",
        )
        versionName = gitVersion.get()

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
            abiFilters += listOf(providers.gradleProperty("abi").getOrElse("arm64-v8a"))
        }
    }

    signingConfigs {
        if (signingProps != null) create("app") {
            storeFile = signingDir.resolve(signingProps.getProperty("storeFile"))
            storePassword = signingProps.getProperty("storePassword")
            keyAlias = signingProps.getProperty("keyAlias")
            keyPassword = signingProps.getProperty("keyPassword")
        }
    }

    buildTypes {
        // A test build is its own app, com.sd.budgetdashboard.test, named
        // "Budget Tracker (test)" (src/debug/res): it installs next to the
        // signed app, never over it, and keeps its own data.
        debug {
            applicationIdSuffix = ".test"
            signingConfigs.findByName("app")?.let { signingConfig = it }
        }
        release {
            signingConfig = signingConfigs.findByName("app")
            optimization {
                enable = false
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

// ONE codebase: the phone has no source of its own for the app. Every build
// (Android Studio or gradlew) rebuilds the frontend if it changed and mirrors
// it and backend/app next to server.py. Both copies are gitignored.
val repoRoot = rootDir.parentFile

val buildFrontend by tasks.registering(Exec::class) {
    val frontend = repoRoot.resolve("frontend")
    workingDir = frontend
    if (System.getProperty("os.name").startsWith("Windows")) commandLine("cmd", "/c", "npm run build")
    else commandLine("npm", "run", "build")
    inputs.property("version", gitVersion) // shown in the page
    inputs.files(fileTree(frontend) { exclude("node_modules", "dist", ".vite", "**/*.tsbuildinfo") })
    outputs.dir(frontend.resolve("dist"))
}

val syncFrontend by tasks.registering(Sync::class) {
    dependsOn(buildFrontend)
    from(repoRoot.resolve("frontend/dist"))
    into("src/main/python/static")
}

val syncBackend by tasks.registering(Sync::class) {
    // Anything in that folder ends up readable in the APK. Keys reach the
    // phone from the linked desktop instead, where the phone encrypts them.
    val strayKey = file("src/main/python/dashboard_credentials.json")
    doFirst { check(!strayKey.exists()) { "Move $strayKey out of the app: it would be packed into the APK unencrypted." } }
    from(repoRoot.resolve("backend/app")) {
        exclude("cli.py", "**/__pycache__")
        exclude("**/data/**", "**/*.enc", "**/.env", "**/*.db", "**/.credentials_key") // never code: keys and data
    }
    into("src/main/python/app")
}

// No APK leaves this build with a key or private data in it: each release APK
// is opened and searched (scripts/check_apk.py), and one that fails is
// deleted and stops the build. Whoever builds it.
val checkReleaseApk by tasks.registering(Exec::class) {
    dependsOn("packageRelease")
    val apk = layout.buildDirectory.file("outputs/apk/release/app-release.apk")
    commandLine("py", "-3.13", "-I", repoRoot.resolve("scripts/check_apk.py").path, apk.get().asFile.path, "--delete")
}
tasks.matching { it.name == "assembleRelease" }.configureEach { dependsOn(checkReleaseApk) }

tasks.matching { it.name == "packageRelease" }.configureEach {
    doFirst { check(signingProps != null) { "No signing key in $signingDir (signing.properties). Restore it from your backup: a new key can't update the app on the phone." } }
}

tasks.matching { it.name == "preBuild" || (it.name.startsWith("merge") && it.name.endsWith("PythonSources")) }
    .configureEach { dependsOn(syncFrontend, syncBackend) }

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.biometric)
    implementation(libs.play.services.code.scanner)
    implementation(libs.play.services.auth)
    implementation(libs.tink.android)
    // Biometric alone brings a version from before file pickers and permission
    // requests, which crashes on both ("Can only use lower 16 bits for requestCode").
    implementation(libs.androidx.fragment)
    testImplementation(libs.junit)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
}