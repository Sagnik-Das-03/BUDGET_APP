plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    id("com.chaquo.python")
}
chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython("py", "-3.13")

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

android {
    namespace = "com.sd.budgetdashboard"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.sd.budgetdashboard"
        minSdk = 24
        targetSdk = 37
        versionCode = 1
        versionName = gitVersion.get()

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildTypes {
        release {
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
    // Anything in that folder ends up readable in the APK. The key is added in
    // the app instead (Security card), where the phone encrypts it.
    val strayKey = file("src/main/python/dashboard_credentials.json")
    doFirst { check(!strayKey.exists()) { "Move $strayKey out of the app: it would be packed into the APK unencrypted." } }
    from(repoRoot.resolve("backend/app")) { exclude("cli.py", "**/__pycache__") }
    into("src/main/python/app")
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