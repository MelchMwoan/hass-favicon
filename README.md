Favicon (Rebranding)
=======
> [!NOTE]
> This is a new version of the original hass-favicon, huge shoutout to @thomasloven for the original version and @snuffy2 for the major improvements.

# Features
- Change the favicon 
- Change the title
![Taskbar Icon](/docs/imgs/taskbar-icon.png)

- Change the shortcut on either iOs or Android when you save the interface to your home screen
<img src="/docs/imgs/mobile-shortcut-android.png" alt="Android Shortcut" width="132" height="170" />

- Change the splash screen
    - This also sets the splash icon on the sidebar and on the auth page

| Splash Screen  | Sidebar | Auth page |
| ------------- | ------------- | ------------- |
| ![Splash Screen](/docs/imgs/splash.png) | ![Sidebar](/docs/imgs/sidebar-icon.png) | ![Auth page](/docs/imgs/auth-icon.png)  |

# Installation instructions
*  Go to HACS
*  Add as a Custom Repository: https://github.com/MelchMwoan/hass-favicon
*  Download `hass-favicon (MelchMwoan)`
*  Restart Home Assistant
*  Get some icons
    *  There are some nice ones available [here](https://github.com/home-assistant/iOS/tree/master/icons/Alternates)
    *  You can generate favicons from them using an online tool, such as [this one](https://realfavicongenerator.net/).
*  Put your icons in e.g. `<your config dir>/www/favicons/`. Note that `<your config dir>/www/` translates to `/local/` for the Icon path.
*  If you created `<your config dir>/www/` you need to restart Home Assistant once before any icons will be found.

## About the icons
`hass-favicon` will scan the specified directory and automatically apply icons when found based on their filename. There are four types of icons, and it's important that you get the filenames correct.
*  `favicon.ico` - The icon which is displayed on the browser tab and in the bookmark menu
*  `favicon-apple-<anything>.png` - The icon which is displayed if you save your interface to the home screen of your iDevice.
*  `favicon-<size>x<size>.png` - Used by android devices. `<size>` indicates the icon size in pixels, e.g. `favicon-1024x1024.png`.
*  `favicon-splash-<anything>.png` - The icon which replaces the default HA logo in the splash screen

> [!WARNING]
> After changing the icons, make sure you reload the integration and hard refresh your browser (Ctrl + F5) to see the changes. You might also need to clear the cache of your browser to get the new icons.

### Disabling icons
This version supports disabling the overrides simply by disabling the integration. However existing shortcuts on either iOS or Android will still show the old icons until you remove and re-add them. This is a limitation of the platforms and not something that can be fixed by this integration.

## Add Integration
[![Open your Home Assistant instance and install hass-favicon.](https://my.home-assistant.io/badges/brand.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=favicon)

OR 
*  Go to your Home Assistant configuration and to Integrations
*  Add a "Favicon" integration

-----

*  Enter your wanted title and the path to your icons. E.g. `Icon path: /local/favicons/`
*  Press submit
*  Refresh the page. Make sure to clear the cache of your browser to get the new icons.

![integration](https://user-images.githubusercontent.com/1299821/65991117-1d068900-e48d-11e9-9002-f2253fafa190.gif)

### Options
*  `title` - The title to display at the top of the window or browser tab.
*  `icon_path:` - The path (frontend path) of the directory containing your icons.

![](https://user-images.githubusercontent.com/1299821/62975899-c29d6480-be1b-11e9-9b6b-9d160ef8b439.jpg)
