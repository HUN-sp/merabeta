plugins {
    id("com.android.application") version "8.7.3" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
}

// OneDrive can lock build files: build.ps1 sets MERABETA_ANDROID_BUILD to a folder outside the synced project.
System.getenv("MERABETA_ANDROID_BUILD")?.let { out ->
    allprojects {
        layout.buildDirectory.set(file("$out/${project.name}"))
    }
}
