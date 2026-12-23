const crypto = require("crypto");
const path = require("path");
const MiniCssExtractPlugin = require("mini-css-extract-plugin");
const CopyWebpackPlugin = require("copy-webpack-plugin");
const { WebpackManifestPlugin } = require("webpack-manifest-plugin");
const HtmlWebpackPlugin = require("html-webpack-plugin");

module.exports = {
  entry: "./src/index.js",
  output: {
    path: path.resolve(__dirname, "dist"),
    filename: "bundle.[contenthash].js"
  },
  resolve: {
    extensions: [".js"]
  },
  module: {
    rules: [
      {
        test: /\.css$/,
        use: [MiniCssExtractPlugin.loader, "css-loader", "postcss-loader"]
      },
      {
        test: /\.js$/,
        exclude: /node_modules/,
        use: {
          loader: "babel-loader",
          options: {
            presets: ["@babel/preset-env", "solid"]
          }
        }
      },
      {
        test: /\.jsx$/,
        use: {
          loader: "babel-loader",
          options: {
            presets: ["@babel/preset-env", "solid"]
          }
        }
      },
      {
        test: /\.js$/,
        include: path.resolve(__dirname, "src/components"),
        exclude: [
          path.resolve(__dirname, "src/components/home/disc.js"),
          /src\/components\/calendar\/(art|calendarModel|calendarDates)\.js$/,
          /src\/components\/forms\/closing\.js$/,
          /src\/components\/announcement\/keyDates\.js$/,
          /src\/components\/policies\/data\.js$/
        ],
        use: [
          "solid-hot-loader",
          {
            loader: "babel-loader",
            options: {
              presets: ["@babel/preset-env", "solid"]
            }
          }
        ]
      },
      { test: /\.md$/, use: "raw-loader" }
    ]
  },
  plugins: [
    new HtmlWebpackPlugin({
      template: "./index.html", // Path to your index.html file
      filename: "index.html", // Output filename
      inject: "body", // Inject the script tag in the body of the HTML file
      publicPath: process.env.NODE_ENV === "production" ? "/static" : "/" // Use /static prefix for production build
    }),
    // MiniCssExtractPlugin to extract css into separate files
    new MiniCssExtractPlugin({
      filename: "main.[contenthash].css"
    }),
    // CopyWebpackPlugin to copy assets folder
    new CopyWebpackPlugin({
      patterns: [
        { from: "assets", to: "assets" } // Specify the source and destination folders
      ]
    }),
    // Manifest file for dynamically finding the files in Django
    new WebpackManifestPlugin()
  ],
  devServer: {
    static: {
      directory: path.resolve(__dirname, "dist"),
      staticOptions: {
        index: "index.html"
      }
    },
    hot: true,
    port: 3000,
    historyApiFallback: true,
    // Django's own pages set the CSRF cookie; here webpack serves them, so
    // without this a first visit to /login can never sign in.
    setupMiddlewares: (middlewares, devServer) => {
      devServer.app.use((req, res, next) => {
        if (!/(^|;\s*)csrftoken=/.test(req.headers.cookie ?? "")) {
          res.cookie("csrftoken", crypto.randomBytes(16).toString("hex"), {
            sameSite: "lax"
          });
        }
        next();
      });
      return middlewares;
    },
    proxy: [
      {
        context: ["/api", "/admin", "/static", "/uploads", "/ckeditor"],
        target: "http://127.0.0.1:8000"
      }
    ]
  }
};
